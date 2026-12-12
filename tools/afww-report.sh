#!/bin/bash
# afww-report.sh [since HH:MM:SS]  summary of the aegisww/arobotww event log on the box, run it when a run is done.
since="${1:-00:00:00}"
ssh 3k 'cat ~/mud/chars/cable/private/afww.log' | python3 -c '
import sys,re,collections
since=sys.argv[1]
ev=[]
for l in sys.stdin:
    p=l.rstrip("\n").split("|")
    if len(p)<8 or p[0]<since: continue
    p[0]=p[0][:8]
    ev.append(p)
lv=collections.OrderedDict()
fights=[];cur=None
for p in ev:
    t,L,s,vn,f,pa,lk,e=p[0],p[1],p[2],int(p[3][2:] or 0),p[4],p[5],p[6],"|".join(p[7:])
    d=lv.setdefault(L,dict(first=t,last=t,skips=0,gather=0,grow=0,cap=0,maxvn=0,kills=0,fightrooms=set()))
    d["last"]=t; d["maxvn"]=max(d["maxvn"],vn)
    d["kills"]=max(d["kills"],int(lk[2:] or 0))
    if e.startswith("kill") and f=="f0" and "sk=" in e: d["skips"]+=1
    if e.startswith("gather-pause"): d["gather"]+=1
    if e.startswith("gather-grow"): d["grow"]+=1
    if e.startswith("cap-pause"): d["cap"]+=1
    if f=="f1" and e.startswith("kill"):
        if cur is None: cur=dict(start=t,L=L,s=s,peak=vn,kills=0)
        cur["peak"]=max(cur["peak"],vn); cur["kills"]=max(cur["kills"],int(lk[2:] or 0)); cur["end"]=t
    elif cur is not None and f=="f0":
        fights.append(cur);cur=None
if cur: fights.append(cur)
print("level  first     last      skipped gather grow cap maxvn kills")
for L,d in lv.items():
    print("%-6s %s  %s  %7d %6d %4d %3d %5d %5d"%(L,d["first"],d["last"],d["skips"],d["gather"],d["grow"],d["cap"],d["maxvn"],d["kills"]))
print("\nstack fights (start, level, step, peak pile, kills at end)")
for x in fights: print(x["start"],x["L"],x["s"],"peak",x["peak"],"kills",x["kills"],"end",x.get("end"))
print("\nlast 8 events:")
for p in ev[-8:]: print("|".join(p))
' "$since"
