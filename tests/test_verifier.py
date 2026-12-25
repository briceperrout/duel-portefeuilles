import json
import subprocess
from datetime import datetime, timezone

import pytest

import duel
import engine
import previsions
import verifier


SATURDAY = datetime(2027, 1, 2, 15, tzinfo=timezone.utc)


def decision(book, day=2, **change):
    return {"portefeuille": book, "decide_le": f"2027-01-{day:02}T15:00:00+00:00", "poids": {"MSFT": .1}, "modele": "m"} | change


def lines(*decisions):
    entries = []
    for number, one in enumerate(decisions, 1):
        one = one if isinstance(one, dict) else decision(one)
        entries.append(engine.seal({"n": number} | one, entries))
    return "".join(json.dumps(e) + "\n" for e in entries)


@pytest.fixture
def repo(tmp_path):
    def run(*command):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                        *command], check=True, capture_output=True)

    def save(text, *options):
        (tmp_path / "journal.jsonl").write_text(text, encoding="utf-8")
        run("add", "-A")
        run("commit", "-qm", "x", *options)
        return verifier.git(tmp_path, "rev-parse", "HEAD").strip()

    run("init", "-q")
    return tmp_path, save


def test_adding_lines_is_fine(repo):
    folder, save = repo
    first = save(lines("vous"))
    save(lines("vous", "solo"))
    assert verifier.check(folder, first, SATURDAY)["journal.jsonl"] == 2
    assert verifier.check(folder, "0" * 40)["journal.jsonl"] == 2      # tout premier envoi d'une branche


def test_a_fully_recomputed_journal_is_refused(repo):
    folder, save = repo
    save(lines("vous", "solo"))
    forged = lines("regle", "solo")
    engine.verify([json.loads(line) for line in forged.splitlines()])      # la chaîne seule ne voit rien
    (folder / "journal.jsonl").write_text(forged, encoding="utf-8")
    with pytest.raises(ValueError, match="déjà publiée a changé"):
        verifier.check(folder)
    save(forged)
    save(lines("regle", "solo", "vous"))
    with pytest.raises(ValueError, match="déjà publiée a changé"):
        verifier.check(folder)


def test_deleting_the_journal_is_refused(repo):
    folder, save = repo
    save(lines("vous"))
    (folder / "journal.jsonl").unlink()
    with pytest.raises(ValueError, match="fichier actuel"):
        verifier.check(folder)


def test_rewritten_history_is_refused(repo):
    folder, save = repo
    published = save(lines("vous"))
    save(lines("regle"), "--amend")
    assert verifier.check(folder)["journal.jsonl"] == 1      # sans la version publiée, rien ne se voit
    with pytest.raises(ValueError, match="réécrit"):
        verifier.check(folder, published)


@pytest.mark.parametrize("bad, message", [
    (decision("equipe", poids={"MSFT": .16}), "plafond"),
    (decision("solo", poids={"GOOG": .1, "GOOGL": .1}), "GOOGL : 20"),
    (decision("vous", poids={"TSLA": 3.0}), "levier"),
    (decision("inconnu"), "inconnu"),
    (decision("equipe", day=1), "antidatée"),
    (decision("equipe", modele=""), "modèle"),
    ({"portefeuille": "equipe"}, "absent"),
])
def test_a_hand_written_line_must_follow_the_rules(repo, bad, message):
    folder, save = repo
    save(lines("vous", bad))
    with pytest.raises(ValueError, match=message):
        verifier.check(folder)


def test_new_lines_must_be_published_before_the_open(repo):
    folder, save = repo
    published = save(lines("vous"))
    save(lines("vous", "solo"))
    at = lambda *when: datetime(*when, tzinfo=engine.NEW_YORK)
    verifier.check(folder, published, at(2027, 1, 4, 9, 29))
    with pytest.raises(verifier.Late, match="04/01/2027"):
        verifier.check(folder, published, at(2027, 1, 4, 9, 30))
    with pytest.raises(ValueError, match="futur"):
        verifier.check(folder, published, at(2027, 1, 1, 12))
    verifier.check(folder, verifier.git(folder, "rev-parse", "HEAD").strip(), at(2027, 3, 1, 12))      # déjà publiée : plus de contrôle


def test_forecasts_are_replayed_too():
    published = duel.load_journal(previsions.JOURNAL)[:2]
    verifier.replay("previsions.jsonl", published)
    alone, group = published
    first = next(iter(group["moyenne"]))
    for wrong in (group | {"moyenne": group["moyenne"] | {first: .9}}, group | {"avis": group["avis"][:4]},
                  group | {"fait_le": "2026-12-20T10:00:00+00:00"}):
        with pytest.raises(ValueError):
            verifier.replay("previsions.jsonl", [alone, wrong])
    with pytest.raises(ValueError, match="1 et 99"):
        verifier.replay("previsions.jsonl", [alone | {"probabilites": alone["probabilites"] | {first: 1.5}}])
    with pytest.raises(verifier.Late):
        verifier.on_time("previsions.jsonl", alone, datetime(2026, 12, 28, 15, tzinfo=timezone.utc))


def report(folder, text, week="2027-01-04", name="equipe.md"):
    path = folder / "dossiers" / week / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_a_published_report_never_changes(repo):
    folder, save = repo
    path = report(folder, "raison")
    save(lines("vous"))
    verifier.check(folder)
    path.write_text("autre raison", encoding="utf-8")
    with pytest.raises(ValueError, match="equipe.md"):
        verifier.check(folder)
    save(lines("vous", "solo"))
    path.write_text("raison", encoding="utf-8")
    save(lines("vous", "solo", "equipe"))
    with pytest.raises(ValueError, match="modifié ou supprimé"):      # remettre l'ancien texte n'efface pas la retouche
        verifier.check(folder)


def test_a_published_report_never_disappears_nor_moves(repo):
    folder, save = repo
    path = report(folder, "raison")
    save(lines("vous"))
    path.rename(path.with_name("autre.md"))
    save(lines("vous", "solo"))
    with pytest.raises(ValueError, match="equipe.md"):
        verifier.check(folder)


def test_a_new_report_must_be_published_before_the_open(repo):
    folder, save = repo
    published = save(lines("vous"))
    report(folder, "raison")
    save(lines("vous", "solo"))
    at = lambda *when: datetime(*when, tzinfo=engine.NEW_YORK)
    verifier.check(folder, published, at(2027, 1, 4, 9, 29))
    done = verifier.git(folder, "rev-parse", "HEAD").strip()
    report(folder, "ajouté après coup", name="6-suite.md")
    save(lines("vous", "solo"), "--allow-empty")
    with pytest.raises(verifier.Late, match="6-suite.md"):
        verifier.check(folder, done, at(2027, 1, 4, 9, 30))


def test_a_monday_catch_up_may_publish_its_reports(repo):
    folder, save = repo
    published = save(lines("vous"))
    report(folder, "raison")
    save(lines("vous", decision("solo", day=4)))      # lundi : exécution mardi
    verifier.check(folder, published, datetime(2027, 1, 4, 18, tzinfo=engine.NEW_YORK))
