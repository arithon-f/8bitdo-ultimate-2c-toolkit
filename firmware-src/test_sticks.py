#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the sticks' whole path (0xb14c: ADC sums to the four reported values) on stock and on the images the app builds.

    PYTHONPATH=. python3 firmware-src/test_sticks.py ultimate-2c-controller-v1.09.dat [backup.bin]

The sticks' scale runs from RAM and calls soft-float code in flash, so a tweak placed over that code leaves half of each
axis at the centre (2026-12-21: 0x9d40). A backup gives that controller's own calibration. Every instruction is
interpreted from the image, except the hardware divider (0x8510).
"""
import struct
import sys
from pathlib import Path

from u2c_customfw.firmware import recipes
from u2c_customfw.ops import with_hidden

M={0:4,1:5,2:8,3:9,4:7,5:6,6:11,7:10,8:14,9:15,10:2,11:3,12:13,13:12,14:1,15:0}
F=0xffffffff; RET=0xfffffff0
class C:
    def __init__(s,img): s.img=img; s.ram={}; s.hit=set(); s.watch=()
    def b(s,a):
        if a in s.ram: return s.ram[a]
        if 0x840000<=a<0x842500: a=a-0x840000+0x6000
        elif a<0x2500: a+=0x6000
        return s.img[a-0x6000] if 0x6000<=a<0x6000+len(s.img) else 0
    def rd(s,a,n): return sum(s.b(a+i)<<8*i for i in range(n))
    def wr(s,a,v,n):
        assert a>=0x840000,hex(a)
        for i in range(n): s.ram[a+i]=v>>8*i&255
    def th(s,a): h=s.rd(a,2); return M[h>>12]<<12|h&0xfff
    def call(s,pc,*a):
        r=(list(a)+[0]*16)[:16]; r[13]=0x843f00; r[14]=RET; n=z=c=v=0; k=0
        def nz(x):
            nonlocal n,z; x&=F; n=x>>31; z=x==0; return x
        def add(x,y,ci=0):
            nonlocal c,v
            t=x+y+ci; q=nz(t); c=int(t>F); v=(~(x^y)&(x^q))>>31&1; return q
        def sub(x,y,ci=1): return add(x,~y&F,ci)
        while pc!=RET:
            k+=1; assert k<200000,'runaway'
            if pc in s.watch: s.hit.add(pc)
            if pc==0x8510:   # the hardware divider; r2: bit 0 signed, bit 1 remainder
                x,y,o=r[0],r[1],r[2]
                if o&1: x-=x>>31<<32; y-=y>>31<<32
                q=abs(x)//abs(y); q=q if (x<0)==(y<0) else -q
                r[0]=(x-q*y if o&2 else q)&F
                pc=r[14] if r[14]==RET else r[14]&~1; continue
            t=s.th(pc); nx=pc+2; d=t&7; m=t>>3&7; i5=t>>6&31; op=t>>11; e=t>>8&7
            if op==0:
                if i5: c=r[m]>>(32-i5)&1
                r[d]=nz(r[m]<<i5)
            elif op==1: i5=i5 or 32; c=r[m]>>(i5-1)&1; r[d]=nz(r[m]>>i5)
            elif op==2: i5=i5 or 32; x=r[m]-(r[m]>>31<<32); c=x>>(i5-1)&1; r[d]=nz(x>>i5)
            elif op==3:
                y=t>>6&7; y=y if t>>10&1 else r[y]; r[d]=sub(r[m],y) if t>>9&1 else add(r[m],y)
            elif op==4: r[e]=nz(t&255)
            elif op==5: sub(r[e],t&255)
            elif op==6: r[e]=add(r[e],t&255)
            elif op==7: r[e]=sub(r[e],t&255)
            elif t>>10==16:
                o=t>>6&15; x,y=r[d],r[m]
                if o==0: r[d]=nz(x&y)
                elif o==1: r[d]=nz(x^y)
                elif o in(2,3,4,7):
                    q=y&255
                    if q:
                        if o==2: c=x>>(32-q)&1 if q<=32 else 0; x=x<<q if q<32 else 0
                        elif o==3: c=x>>(q-1)&1 if q<=32 else 0; x=x>>q if q<32 else 0
                        elif o==4: w=x-(x>>31<<32); q=min(q,32); c=w>>(q-1)&1; x=w>>q
                        else: raise Exception('ror')
                    r[d]=nz(x)
                elif o==5: r[d]=add(x,y,c)
                elif o==6: r[d]=sub(x,y,c)
                elif o==8: nz(x&y)
                elif o==9: r[d]=sub(0,y)
                elif o==10: sub(x,y)
                elif o==11: add(x,y)
                elif o==12: r[d]=nz(x|y)
                elif o==13: r[d]=nz(x*y)
                elif o==14: r[d]=nz(x&~y)
                else: r[d]=nz(~y)
            elif t>>10==17:
                o=t>>8&3; h=d|t>>4&8; q=t>>3&15; y=pc+4 if q==15 else r[q]
                if o==0: r[h]=(r[h]+y)&F
                elif o==1: sub(r[h],y)
                elif o==2:
                    if h==15: nx=y&~1
                    else: r[h]=y
                else: nx=y&~1 if y!=RET else RET
            elif op==9: r[e]=s.rd((pc+4&~3)+(t&255)*4,4)
            elif t>>12==5:
                o=t>>9&7; a_=(r[m]+r[t>>6&7])&F
                if o<3: s.wr(a_,r[d],(4,2,1)[o])
                else:
                    x=s.rd(a_,{3:1,4:4,5:2,6:1,7:2}[o])
                    if o==3: x=(x^128)-128&F
                    if o==7: x=(x^32768)-32768&F
                    r[d]=x
            elif 12<=op<=17:
                z_=(4,4,1,1,2,2)[op-12]; a_=r[m]+i5*z_
                if op&1: r[d]=s.rd(a_,z_)
                else: s.wr(a_,r[d],z_)
            elif op==18: s.wr(r[13]+(t&255)*4,r[e],4)
            elif op==19: r[e]=s.rd(r[13]+(t&255)*4,4)
            elif op==20: r[e]=(pc+4&~3)+(t&255)*4
            elif op==21: r[e]=r[13]+(t&255)*4
            elif t>>8==0xb0: r[13]+=(t&127)*(-4 if t&128 else 4)
            elif t>>9==0x5a:
                for i in reversed([i for i in range(8) if t>>i&1]+([14] if t&256 else [])): r[13]-=4; s.wr(r[13],r[i],4)
            elif t>>9==0x5e:
                for i in [i for i in range(8) if t>>i&1]+([15] if t&256 else []):
                    x=s.rd(r[13],4); r[13]+=4
                    if i==15: nx=x if x==RET else x&~1
                    else: r[i]=x
            elif t>>12==13 and (t>>8&15)<14:
                if (z,not z,c,not c,n,not n,v,not v,c and not z,not c or z,n==v,n!=v,not z and n==v,z or n!=v)[t>>8&15]: nx=pc+4+2*((t&255)-(t&128)*2)
            elif op==28: nx=pc+4+2*((t&0x7ff)-(t&0x400)*2)
            elif op==30:
                t2=s.th(pc+2); o=(t&0x7ff)<<12|(t2&0x7ff)<<1; r[14]=pc+4|1; nx=pc+4+o-(o&1<<22)*2
            else: raise Exception(f'{t:04x} at {pc:x}')
            pc=nx
        return r[0]

KEYS = with_hidden("battery_alerts,ble_fast,bt_rumble,bt_rumble_long,bt_xbox,cable_360,cpu_rest,dim_leds,fast_scan,fixes,home_hold,"
                   "multi_host,ring_normal,settings,stick_precision".split(","))
SUMS, COUNT = (0x843404, 0x8433DC, 0x843408, 0x8433E0), 0x8433FE           # LX LY RX RY, added up by 0xb388
OUT = (("LX", 0x8433EC), ("LY", 0x8433F6), ("RX", 0x8433E4), ("RY", 0x8433E6))
# what 0x74000 holds, with round numbers: the sticks' 4 lows, 4 highs and a flag, the triggers' 4 ends and a flag; then the centres
CAL = struct.pack("<15H", 700, 800, 750, 650, 3400, 3300, 3350, 3450, 1, 2300, 2150, 2900, 2850, 1, 0)
CENTRES = struct.pack("<4H", 2150, 2100, 2050, 2200)


def sweep(img, cal, centres, steps=24, watch=()):
    lows, highs, mid = struct.unpack("<4H", cal[:8]), struct.unpack("<4H", cal[8:16]), struct.unpack("<4H", centres)
    got, hit = {}, set()
    for axis in range(4):
        rows = []
        for i in range(steps + 1):
            c = C(img)
            c.watch = watch
            for k, v in enumerate(cal):
                c.wr(0x8437EC + k, v, 1)
            for k, v in enumerate(centres):
                c.wr(0x843854 + k, v, 1)
            c.wr(0x8433D7, 7, 1)        # calibration already loaded
            c.wr(0x8439E0, 0x0303, 2)   # motors at rest, and a battery level already shown, as in use
            c.wr(0x843417, 50, 1)
            raw = list(mid)
            raw[axis] = lows[axis] + (highs[axis] - lows[axis]) * i // steps
            raw[1] = 0xFFF - raw[1]     # 0xb1d6 turns this one round
            for a, v in zip(SUMS, raw):
                c.wr(a, v * 4, 4)       # two passes, each twice the value: 0xb182 halves the average
            c.wr(COUNT, 2, 2)
            c.call(0xB14C)
            rows.append(tuple(c.rd(a, 2) for _, a in OUT))
            hit |= c.hit
        got[axis] = rows
    return got, hit


def main():
    stock = Path(sys.argv[1]).read_bytes()[0x1C:]
    cal, centres = CAL, CENTRES
    if len(sys.argv) > 2:
        b = Path(sys.argv[2]).read_bytes()
        cal, centres = b[0x74000:0x74000 + 30], b[0x75000:0x75008]
    want, hit = sweep(stock, cal, centres, watch=(0x9D40,))
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        fails += not ok
        print(("ok   " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))

    for axis, (name, _) in enumerate(OUT):
        v = [r[axis] for r in want[axis]]
        check(f"stock {name} reaches both ends", min(v) <= 0x200 and max(v) >= 0xFDFF, f"{min(v)}-{max(v)}")
    check("the scale goes through 0x9d40, so nothing may be placed there", 0x9D40 in hit)
    swap = lambda old, new: [new if k == old else k for k in KEYS]
    for label, keys in (("every tweak", KEYS), ("Sticks keep it awake alone", swap("fixes", "idle_sticks")), ("Faster reconnect alone", swap("fixes", "idle_reconnect")),
                        ("Unfiltered stick movement", swap("stick_precision", "stick_raw")), ("without either stick tweak", [k for k in KEYS if k != "stick_precision"])):
        try:
            same = sweep(recipes.build(stock, keys), cal, centres)[0] == want
        except Exception as e:
            check(f"{label}: the sticks give the same as stock", False, repr(e))
        else:
            check(f"{label}: the sticks give the same as stock", same)
    over = [r.key for r in recipes.RECIPES.values() for e in r.edits if e.addr < 0x9E68 and e.addr + e.size > 0x9D40]
    check("no tweak writes over it", not over, " ".join(over))
    print(f"{fails} failed" if fails else "all passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
