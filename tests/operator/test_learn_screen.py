"""The Learn screen must never be a button that does nothing.

The defect this screen exists alongside is the pair of Start Menu shortcuts
that point at files which no longer exist: because they launch under
``pythonw``, clicking them produces no window and no error at all. A new hire
clicks, nothing happens, forever, and concludes they broke it.

A screen whose whole job is "open the documentation" is one careless commit
away from the same failure — a renamed doc, a moved directory, a checkout
without ``docs/``. These tests hold the line: every button is enabled only
when its file is on disk, and a missing file states where it looked.
"""

from pathlib import Path

import pytest

from terranova_operator.screens.learn import LEARN_RESOURCES, LearnScreen


REPO_ROOT = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------
# The resources are real
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "resource", LEARN_RESOURCES, ids=[r.key for r in LEARN_RESOURCES]
)
def test_every_advertised_resource_exists_in_the_repo(resource):
    """Every document the screen offers must actually be in the checkout.

    This is the test that fires when a doc is renamed or moved. Without it
    the screen degrades silently into disabled buttons, which is better than
    the Start Menu but still means a new hire finds nothing.
    """
    path = resource.path(REPO_ROOT)
    assert path.is_file(), f"{resource.key} advertised at {resource.relative_path}"


def test_the_training_deck_is_self_contained():
    """The deck must open from a checkout with no network and no server.

    Its screenshots are embedded as data URIs precisely so a new hire on a
    truck with no signal can still open it. A deck that silently loses its
    images is worse than no deck, because nothing announces the loss.
    """
    deck = next(r for r in LEARN_RESOURCES if r.key == "deck").path(REPO_ROOT)
    html = deck.read_text(encoding="utf-8")
    assert "data:image/png;base64," in html

    # Google Fonts is the only external reference permitted; everything else
    # must be inline, or the deck degrades on a truck with no signal.
    for pattern in ('src="http', "src='http", 'href="http'):
        for chunk in html.split(pattern)[1:]:
            assert chunk.startswith(("s://fonts.googleapis.com",
                                     "s://fonts.gstatic.com")), chunk[:80]

    # And the fonts it does fetch must degrade rather than disappear: every
    # font-family needs a stack that ends somewhere the OS can supply.
    import re
    for stack in re.findall(r"font-family:([^;}]+)", html):
        assert any(g in stack for g in ("sans-serif", "monospace")), stack


# --------------------------------------------------------------------------
# A button is a promise
# --------------------------------------------------------------------------

def test_buttons_are_enabled_when_the_files_are_there(qtbot):
    screen = LearnScreen(repo_root=REPO_ROOT)
    qtbot.addWidget(screen)
    for resource in LEARN_RESOURCES:
        button, status = screen._rows[resource.key]
        assert button.isEnabled(), resource.key
        assert str(resource.path(REPO_ROOT)) == status.text()


def test_a_missing_file_disables_its_button_and_says_where_it_looked(qtbot, tmp_path):
    """An empty directory stands in for a broken checkout.

    Every button must be disabled and every status must name the path, so the
    person in front of it can see what is missing rather than clicking into
    silence.
    """
    screen = LearnScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    for resource in LEARN_RESOURCES:
        button, status = screen._rows[resource.key]
        assert not button.isEnabled(), resource.key
        assert "Not found at" in status.text()
        assert str(tmp_path) in status.text()


def test_open_refuses_a_file_that_vanished_since_the_last_refresh(qtbot, tmp_path,
                                                                 monkeypatch):
    """Existence is re-checked at click time, not trusted from the refresh.

    A file can be deleted between the screen rendering and the click. Handing
    a stale path to the OS handler is exactly how a click becomes a silent
    no-op, which is the failure mode this whole screen is a reaction to.
    """
    opened: list[str] = []
    monkeypatch.setattr(
        "terranova_operator.screens.learn.QDesktopServices.openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )

    resource = LEARN_RESOURCES[0]
    target = tmp_path / resource.relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("<p>stand-in</p>", encoding="utf-8")

    screen = LearnScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen._rows[resource.key][0].isEnabled()

    # It opens while the file is there...
    assert screen._open(resource) is True
    assert len(opened) == 1

    # ...and refuses, rather than handing off a dead path, once it is gone.
    target.unlink()
    assert screen._open(resource) is False
    assert len(opened) == 1, "a vanished file must not reach the OS handler"
    assert not screen._rows[resource.key][0].isEnabled(), (
        "the refusal must also update the screen, or the button keeps "
        "promising something it cannot deliver"
    )


def test_refresh_recovers_when_a_file_reappears(qtbot, tmp_path):
    """Disabling must not be a one-way door.

    A checkout can be repaired while the app is running; the screen re-reads
    from disk on every refresh rather than caching the first answer.
    """
    resource = LEARN_RESOURCES[0]
    screen = LearnScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert not screen._rows[resource.key][0].isEnabled()

    target = tmp_path / resource.relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("<p>stand-in</p>", encoding="utf-8")
    screen.refresh()
    assert screen._rows[resource.key][0].isEnabled()
