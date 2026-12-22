from streamlit.testing.v1 import AppTest

def test_resolution_ui():
    app = AppTest.from_string("""
import streamlit as st
from buildscope.id_review import review_controls
from buildscope.takeoff import build_estimate
from buildscope.models import Chunk
from unittest.mock import Mock
if "sample_state" not in st.session_state:
    chunks=[Chunk(id=f"d:1:{i}",document_id="d",page=1,source=s,text=f"Element: {name}\\nWork: concrete\\nCount: 1\\nLength: 1800\\nWidth: 1300\\nDepth: 300\\nDimension unit: mm") for i,(name,s) in enumerate([("F03","vision"),("FO3","ocr")])]
    chunks.append(Chunk(id="r:1:0",document_id="r",page=1,source="table",text="Work | Unit | Rate | Currency\\nconcrete | m3 | 5000 | INR"))
    st.session_state.sample_state={"last":build_estimate(chunks,Mock(enabled=False))}
s=st.session_state.sample_state
review_controls(s,None,Mock(),lambda *args:None)
for row in s["last"]["rows"]: st.text(str(row["amount"]))
""",default_timeout=30).run()
    assert not app.exception and app.button[0].disabled
    app.radio[0].set_value("Only F03")
    app.text_input[0].set_value("Reviewer")
    app.checkbox[0].check().run()
    assert not app.button[0].disabled
    app.button[0].click().run()
    assert not app.exception and [t.value for t in app.text]==["3510.00"]
