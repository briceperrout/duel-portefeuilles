import json
import subprocess

import pytest

import engine
import verifier


def lines(*books):
    entries = []
    for book in books:
        entries.append(engine.seal({"portefeuille": book}, entries))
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
    assert verifier.check(folder, first)["journal.jsonl"] == 2
    assert verifier.check(folder, "0" * 40)["journal.jsonl"] == 2      # tout premier envoi d'une branche


def test_a_fully_recomputed_journal_is_refused(repo):
    folder, save = repo
    save(lines("vous", "solo"))
    forged = lines("autre", "solo")
    engine.verify([json.loads(line) for line in forged.splitlines()])      # la chaîne seule ne voit rien
    (folder / "journal.jsonl").write_text(forged, encoding="utf-8")
    with pytest.raises(ValueError, match="déjà publiée a changé"):
        verifier.check(folder)
    save(forged)
    save(lines("autre", "solo", "vous"))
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
    save(lines("autre"), "--amend")
    assert verifier.check(folder)["journal.jsonl"] == 1      # sans la version publiée, rien ne se voit
    with pytest.raises(ValueError, match="réécrit"):
        verifier.check(folder, published)
