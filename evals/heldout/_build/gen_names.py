"""Coined fallback name pools, seed 10101 (used only if WP-DATA held-out pools are missing). Screened vs raw lists."""
import csv, random, sys
sys.path.insert(0, "/home/atul-boyal/Projects/KayaAIHackathon/kaya_hackathon/evals/heldout/_build")
from lib import *
from rapidfuzz import fuzz, process
csv.field_size_limit(10**9)
names = set()
with open(RAW/"lists"/"ofac_sdn.csv", newline="", encoding="utf-8", errors="ignore") as f:
    for r in csv.reader(f):
        if len(r) > 1: names.add(r[1].upper())
with open(RAW/"lists"/"trade_gov_consolidated_screening_list.csv", newline="", encoding="utf-8", errors="ignore") as f:
    for r in csv.DictReader(f):
        names.add(r["name"].upper())
        for a in (r.get("alt_names") or "").split(";"):
            if a.strip(): names.add(a.strip().upper())
names = list(names); print(len(names))
r = random.Random(10101)
A = "Brel Cavan Dorrin Fenwick Garrow Halden Istral Jorvik Kestrel Lanmoor Marvane Norwick Ostler Pellam Quillon Rastor Sendall Torvane Ulmere Vessant Warrick Yarrow Zenmoor Alderon Brindle Corvell Draymore Elstow Fallow Granby Hollin Ivenar Jessop Kellan Lorimer Maddox Nestor Orrick Pemrose Radnor Selwyn Tavish Umberly Venner Wexcombe Ashgrove Bexley Calder Dunmere Eastlin Farrand Gilmont Harrod Ingram Jarrow Kinvale Larkin Merrow Oakhurst Penhale Redmoor Stannard Thornby Valmont".split()
B = "Electric Power Systems Controls Industries Engineering Manufacturing Energy Switchgear Dynamics Technologies Equipment Works Components Supply Group Mechanical Electrical Fabrication Instruments Machinery Solutions".split()
S = ["", " Inc.", " LLC", " Corp.", " Ltd.", " Co.", " Holdings", " GmbH", " Pty Ltd", " S.A."]
out = set()
while len(out) < 140:
    n = f"{r.choice(A)} {r.choice(A)} {r.choice(B)}{r.choice(S)}".replace("  ", " ").strip()
    if len(set(n.split()[:2])) < 2: continue
    best = process.extractOne(n.upper(), names, scorer=fuzz.token_set_ratio)
    if best[1] < 80: out.add(n)
(BUILD/"coined_companies.txt").write_text("\n".join(sorted(out)))
F = "Alma Brent Carla Dario Elena Felix Greta Hugo Imani Jonas Kira Lars Maren Nils Odile Pavel Quinn Rhea Soren Talia Ulric Vera Wade Xenia Yosef Zara Anders Bianca Corin Dalia Emeric Fiona Gideon Helga Idris Jorun Kasper Livia Marek Neve Orson Petra Rolf Sabine Tobias".split()
L = "Ahlberg Brandt Castellan Dunleavy Eklund Farquhar Grunwald Halvorsen Iverson Jankowski Kvist Lindqvist Marchetti Nordgren Oyelaran Pellegrin Quarles Rasmussen Sundqvist Thackeray Underhill Vasquez Westmoreland Yakubu Zielinski Abernathy Bergstrom Calloway Devereux Ellingsen Fairbanks".split()
ps = set()
while len(ps) < 80: ps.add(f"{r.choice(F)} {r.choice(L)}")
(BUILD/"coined_people.txt").write_text("\n".join(sorted(ps)))
print(len(out), len(ps), sorted(out)[:6])
