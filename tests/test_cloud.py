from pathlib import Path
from streamlit.testing.v1 import AppTest


def test_cloud_gate(monkeypatch):
    monkeypatch.delenv("BUILDSCOPE_PUBLIC_AI", raising=False)
    path = Path(__file__).parents[1] / "public_demo.py"
    monkeypatch.setenv("BUILDSCOPE_GROQ_KEY", "gsk_" + "x"*30)
    monkeypatch.delenv("BUILDSCOPE_PASSWORD", raising=False)
    app = AppTest.from_file(str(path), default_timeout=60).run()
    assert not app.exception and not app.get("file_uploader")
    assert all("AI workspace" not in r.options for r in app.radio)
    monkeypatch.setenv("BUILDSCOPE_PASSWORD", "test-only-passphrase")
    app = AppTest.from_file(str(path), default_timeout=60).run()
    assert app.session_state["demo_workspace"]["provider"].enabled is False
    app.sidebar.radio[0].set_value("AI workspace").run()
    assert not app.get("file_uploader")
    app.text_input[0].set_value("wrong")
    app.button[0].click().run()
    assert app.error and not app.get("file_uploader")
    app.text_input[0].set_value("test-only-passphrase")
    app.button[0].click().run()
    assert not app.exception and app.get("file_uploader")
    assert app.session_state["private_workspace"]["provider"].enabled
    app.sidebar.button[0].click().run()
    assert not app.get("file_uploader")
    assert "private_workspace" not in app.session_state


def test_visitor_workspace(monkeypatch):
    path = Path(__file__).parents[1] / "public_demo.py"
    monkeypatch.setenv("BUILDSCOPE_PUBLIC_AI","1")
    monkeypatch.delenv("BUILDSCOPE_PASSWORD", raising=False)
    monkeypatch.delenv("BUILDSCOPE_GROQ_KEY", raising=False)
    app = AppTest.from_file(str(path), default_timeout=60).run()
    assert not app.exception and all("AI workspace" not in r.options for r in app.radio)
    monkeypatch.setenv("BUILDSCOPE_GROQ_KEY", "gsk_" + "x"*30)
    app = AppTest.from_file(str(path), default_timeout=60).run()
    app.sidebar.radio[0].set_value("AI workspace").run()
    assert not app.exception and app.get("file_uploader")
    assert not any(t.label == "Workspace password" for t in app.text_input)
    state = app.session_state["private_workspace"]
    assert state["cfg"].max_documents == 3 and state["cfg"].max_upload_bytes == 10*1024**2
    next(b for b in app.button if b.label=="Load sample footing and rates").click().run()
    assert not app.exception and len(state["db"].documents()) == 2
    assert state["provider"].requests_used == 0
    assert next(b for b in app.button if b.label=="Generate estimate").disabled


def test_cloud_budget(monkeypatch):
    import dashboard as d
    import pytest
    from types import SimpleNamespace
    monkeypatch.setenv("BUILDSCOPE_PUBLIC_AI", "1")
    budget = (d.threading.Lock(), {})
    monkeypatch.setattr(d, "cloud_budget", lambda: budget)
    monkeypatch.setattr(d.Provider, "_chat", lambda *args: "ok")
    ai = d.CloudProvider(d.Settings(provider="openai_compatible"))
    other = d.CloudProvider(ai.config)
    for _ in range(10):
        assert ai._chat("", "", "text") == "ok"
    with pytest.raises(d.ModelError):
        other._chat("", "", "text")
    assert other._chat("", "", "vision") == "ok"
    budget[1]["text"]["calls"] = [d.time.monotonic()-61]*10
    assert ai._chat("", "", "text") == "ok"
    ai._response_received("text", SimpleNamespace(status_code=429, headers={"retry-after":"12"}))
    with pytest.raises(d.ModelError):
        other._chat("", "", "text")
    assert other._chat("", "", "vision") == "ok"


def test_session_cache(monkeypatch):
    import dashboard as d
    from buildscope.models import AnswerDraft
    calls = []
    def fake(*args):
        calls.append(1)
        return AnswerDraft()
    monkeypatch.setattr(d.Provider, "structured", fake)
    ai = d.CloudProvider(d.Settings())
    for _ in range(2):
        ai.structured("sys", "question", AnswerDraft)
    assert len(calls) == 1 and ai.cache_hits == 1
    ai.structured("sys", "different", AnswerDraft)
    d.CloudProvider(ai.config).structured("sys", "question", AnswerDraft)
    assert len(calls) == 3


def test_samples_only_and_clear(monkeypatch):
    monkeypatch.setenv("BUILDSCOPE_PUBLIC_AI","1")
    monkeypatch.setenv("BUILDSCOPE_SAMPLES_ONLY","1")
    monkeypatch.setenv("BUILDSCOPE_GROQ_KEY","gsk_"+"x"*32)
    path=Path(__file__).parents[1]/"public_demo.py"
    def visit():
        app=AppTest.from_file(str(path),default_timeout=60).run()
        app.sidebar.radio[0].set_value("AI workspace").run()
        assert not app.exception and not app.get("file_uploader")
        return app
    a,b=visit(),visit()
    state=a.session_state["private_workspace"]
    second=b.session_state["private_workspace"]
    root=Path(state["temp"].name)
    assert root!=Path(second["temp"].name)
    next(x for x in a.button if x.label=="Load sample footing and rates").click().run()
    assert len(state["db"].documents())==2 and not second["db"].documents()
    assert state["provider"].requests_used==0
    for x in a.button:
        if x.label in ("Find cited answer","Run read-only agent","Generate estimate","Extract stated BOQ"):
            assert x.disabled
    next(x for x in a.sidebar.button if x.label=="Clear AI workspace").click().run()
    assert not a.exception and not root.exists()
    assert Path(second["temp"].name).exists()
