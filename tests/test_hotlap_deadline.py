"""Direct source tests for deadline, per-model filter and data retention."""
import json, tempfile, struct, pathlib, sys, time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from core.assetto import AssettoManager,Timing
def narrow(v):
    b=v.encode();return bytes([len(b)])+b
def wide(v):return bytes([len(v)])+v.encode("utf-32-le")
def session(track,kind=1):
    return bytes([50,4,0,0,1])+wide("test")+narrow(track)+narrow("")+narrow("practice")+struct.pack("<BHHHBB",kind,120,0,0,20,30)+narrow("clear")+struct.pack("<i",0)
def lap(car,n,ms,cuts=0):
    return struct.pack("<BBIBB",73,car,ms,cuts,1)+struct.pack("<BIHBf",car,ms,n,0,1.0)
def driver(car,name,model):
    return bytes([51])+wide(name)+wide("guid-"+name)+bytes([car])+narrow(model)+narrow("skin")
with tempfile.TemporaryDirectory() as td:
    m=AssettoManager(pathlib.Path(td));m.save("hot",{"track":"track","cars":"car_a;car_b"},create=True)
    e=m.new_challenge("hot")
    # New connection and second car models scored separately; repeated driver in another car is distinct.
    t=Timing(m.path("hot"),challenge=e);t.receive(session("track"));t.receive(driver(0,"One","car_a"));t.receive(driver(1,"One","car_b"))
    t.receive(lap(0,1,92000));t.receive(lap(1,1,91000));t.receive(lap(1,2,90000,1))
    b=m.challenge_board("hot");assert len(b["rows"])==2 and b["rows"][0]["model"]=="car_b"
    assert len(m.challenge_board("hot",e["id"],"car_a")["rows"])==1
    # Another practice session with same GUID preserves challenge row.
    t.receive(session("track"));t.receive(driver(0,"One","car_a"));t.receive(lap(0,1,93000))
    assert m.challenge_board("hot",e["id"],"car_a")["rows"][0]["pace"]["valid"]==2
    # Wrong track, qualifying (rather than practice), or expired event cannot affect challenge.
    t.receive(session("wrongtrack"));t.receive(lap(0,1,80000))
    t.receive(session("track",2));t.receive(lap(0,1,80000))
    t.challenge={**e,"end":time.time()-1}
    t.receive(session("track"));t.receive(lap(0,1,80000))
    assert m.challenge_board("hot",e["id"],"car_a")["rows"][0]["pace"]["valid"]==2
    assert len(m.history("hot"))==7
    assert m.challenge_state(t.challenge)=="closed"
    # Close and start new event without deleting or mixing old results.
    m.close_challenge("hot");e2=m.new_challenge("hot")
    assert not m.challenge_board("hot",e2["id"])["rows"]
    assert m.challenge_board("hot",e["id"])["rows"]
    print("PASS: per-car ranking, practice resets, challenge deadline, wrong-track/qualify exclusions, archive and separate challenge")
