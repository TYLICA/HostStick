"""Independent packets: prove separate sessions, deduplication and invalid-lap exclusion."""
import json, tempfile, struct, pathlib, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from core.assetto import AssettoManager, Timing
def narrow(v):
    b=v.encode();return bytes([len(b)])+b
def wide(v):return bytes([len(v)])+v.encode("utf-32-le")
def session(index,name,typ):
    return bytes([50,4,index,index,3])+wide("test")+narrow("track")+narrow("")+narrow(name)+struct.pack("<BHHHBB",typ,15,12,30,20,30)+narrow("clear")+struct.pack("<i",0)
def lap(n,ms,cuts=0):
    return struct.pack("<BBIBB",73,0,ms,cuts,1)+struct.pack("<BIHBf",0,ms,n,0,1.0)
with tempfile.TemporaryDirectory() as td:
    m=AssettoManager(pathlib.Path(td));m.save("test",{},create=True)
    t=Timing(m.path("test"))
    t.receive(session(0,"Practice",1))
    t.receive(bytes([51])+wide("Driver")+wide("fixture-guid")+bytes([0])+narrow("car")+narrow("skin"))
    assert t.receive(lap(1,90000))
    assert t.snapshot()["drivers"][0]["pace"]["stddev"] is None
    t.receive(lap(2,92000));t.receive(lap(2,92000));t.receive(lap(3,88000,1))
    old=t.session_id;stats=t.snapshot()["drivers"][0]["pace"]
    assert stats=={"valid":2,"invalid":1,"avg":91000,"stddev":1414,"best":90000,"worst":92000,"spread":2000,"delta":1000},stats
    assert t.snapshot()["drivers"][0]["last_invalid"]
    t.receive(session(1,"Race",3));new=t.session_id
    assert new!=old and t.snapshot()["drivers"][0]["pace"]["valid"]==0
    t.receive(lap(1,89000))
    assert t.snapshot()["drivers"][0]["pace"]["avg"]==89000
    assert m.pace("test",old)["rows"][0]["pace"]==stats
    assert m.pace("test",new)["rows"][0]["pace"]["valid"]==1
    assert len(m.pace("test")["sessions"])==2 and len(m.history("test"))==4
    before=t.bad_packets;t.receive(b"\x35\x00")
    assert t.bad_packets==before+1
    print("PASS: sample deviation, duplicate packet, invalid cut, distinct sessions, historical session, malformed packet")
