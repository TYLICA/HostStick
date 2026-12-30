#!/usr/bin/env python3
"""Synthetic test sender implementing independently assembled ACSP v4 messages."""
import configparser, math, socket, struct, time
p=configparser.ConfigParser();p.read("cfg/server_cfg.ini");server=p["SERVER"]
def wide(s):return bytes((len(s),))+s.encode("utf-32-le")
def narrow(s):
    b=s.encode();return bytes((len(b),))+b
def session():
    practice_only="QUALIFY" not in p
    idx=0 if practice_only else 1
    count=1 if practice_only else 3
    kind=1 if practice_only else 2
    title="Hotlap Practice" if practice_only else "Qualifying"
    minutes=int(p["PRACTICE"]["TIME"]) if practice_only else 15
    return bytes((50,4,idx,idx,count))+wide(server["NAME"])+narrow(server["TRACK"])+narrow(server["CONFIG_TRACK"])+narrow(title)+struct.pack("<BHHHBB",kind,minutes,0,0,22,32)+narrow("clear")+struct.pack("<i",3000)
def connect(c,name,model):
    return bytes((51,))+wide(name)+wide("test-guid-"+str(c))+bytes((c,))+narrow(model)+narrow("default")
names=["Alex Morgan","Sam de Vries","Taylor Chen","Jamie Silva","Morgan Lee","Casey Rossi"]
model=server["CARS"].split(";")[0]
sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);sock.bind(("127.0.0.1",int(server["UDP_PLUGIN_LOCAL_PORT"])))
peer=("127.0.0.1",int(server["UDP_PLUGIN_ADDRESS"].split(":")[-1]))
sock.settimeout(.1)
print("Synthetic ACSP fixture: not game server",flush=True)
sock.sendto(session(),peer)
for c,n in enumerate(names):sock.sendto(connect(c,n,model),peer)
times=[91234,91780,92914,93172,94481,95150]
for lap, extra in enumerate([1200,600,0,350,2400,-900],1):
    for c in range(len(names)):
        cut = 1 if lap==6 else 0
        scale=lambda j: 1 if j==0 else [.20,1.8,.55,2.4,.75][j-1]
        entries=b"".join(struct.pack("<BIHB",j,times[j]+round(extra*scale(j)),lap,0) for j in range(len(names)))
        sock.sendto(struct.pack("<BBIBB",73,c,times[c]+round(extra*scale(c)),cut,len(names))+entries+struct.pack("<f",0.98),peer)
start=time.monotonic()
while True:
    for c in range(len(names)):
        a=(time.monotonic()-start)/28*math.tau+c*.74
        x=200*math.cos(a)+35*math.cos(3*a);z=115*math.sin(a)+38*math.sin(2*a)
        msg=struct.pack("<BBffffffBHf",53,c,x,0,z,45+c,0,15,4,6800,(a/math.tau)%1)
        sock.sendto(msg,peer)
    try:sock.recvfrom(1024)
    except socket.timeout:pass
    time.sleep(.15)
