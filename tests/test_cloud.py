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


def test_cloud_budget(monkeypatch):
    import dashboard
    import pytest
    monkeypatch.setattr(dashboard, "cloud_budget", lambda: budget)
    budget = (dashboard.threading.Lock(), [])
    monkeypatch.setattr(dashboard.Provider, "_chat", lambda self: "ok")
    model = dashboard.CloudProvider(dashboard.Settings())
    for _ in range(5):
        assert model._chat() == "ok"
    with pytest.raises(dashboard.ModelError):
        model._chat()
    budget[1][:] = [dashboard.time.monotonic()-90]*40
    with pytest.raises(dashboard.ModelError):
        model._chat()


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
    assert state["cfg"].max_documents == 2 and state["cfg"].max_upload_bytes == 5*1024**2
    next(b for b in app.button if b.label=="Load sample footing and rates").click().run()
    assert not app.exception and len(state["db"].documents()) == 2
    assert state["provider"].requests_used == 0
    assert next(b for b in app.button if b.label=="Generate estimate").disabled


def test_visitor_call_limit(monkeypatch):
    import dashboard
    import pytest
    monkeypatch.setenv("BUILDSCOPE_PUBLIC_AI","1")
    budget = (dashboard.threading.Lock(), [])
    monkeypatch.setattr(dashboard, "cloud_budget", lambda: budget)
    monkeypatch.setattr(dashboard.Provider, "_chat", lambda self: "ok")
    model = dashboard.CloudProvider(dashboard.Settings(provider="openai_compatible"))
    for _ in range(5):
        assert model._chat()=="ok"
    budget[1].clear()
    assert not model.enabled
    with pytest.raises(dashboard.ModelError):
        model._chat()
    assert dashboard.CloudProvider(model.config).enabled
