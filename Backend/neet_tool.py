#!/usr/bin/env python3
"""
neet_tool.py - single-file NEET-style question dataset + modification checker.

USAGE
  python neet_tool.py generate --n 3000 --out neet_reference.json
  python neet_tool.py check incoming.json --ref neet_reference.json --out report.json
  python neet_tool.py stats neet_reference.json

All questions are ORIGINAL (template/fact-table generated, answers computed in
code). They imitate NEET style and syllabus; they are NOT copies of real papers.
Use `check` to compare any incoming question set (e.g. a paper you hold legally)
against the reference set and see: UNCHANGED / REORDERED_OPTIONS / MODIFIED / NEW.

incoming.json: a single question object or a list of them, same schema as output:
  {"question": "...", "options": {"A": "..","B": "..","C": "..","D": ".."}, "answer": "B"}
"""
import argparse, hashlib, json, random, re, sys
from collections import Counter
from difflib import SequenceMatcher

try:
    from rapidfuzz import fuzz  # optional, much faster
except ImportError:
    fuzz = None

# ---------------------------------------------------------------- helpers
def norm(s):
    return re.sub(r"[^\w.]+", " ", str(s).lower()).strip()

def fmt(x):
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.4g}"

def build(rng, subj, chapter, diff, stem, correct, wrong, expl):
    uniq = []
    for w in wrong:
        if w != correct and w not in uniq:
            uniq.append(w)
    if len(uniq) < 3:
        return None
    opts = [correct] + uniq[:3]
    rng.shuffle(opts)
    L = "ABCD"
    return {
        "subject": subj, "chapter": chapter, "difficulty": diff,
        "question": stem,
        "options": dict(zip(L, opts)),
        "answer": L[opts.index(correct)],
        "answer_text": correct,
        "explanation": expl,
    }

def nums(c, cands, unit=""):
    """3 numeric distractor strings around correct value c."""
    vals = []
    def add(v):
        if v > 0 and abs(v - c) > 1e-9 and all(abs(v - u) > 1e-9 for u in vals):
            vals.append(v)
    for v in cands: add(v)
    for v in (c * 2, c / 2, c + 1, c * 10, c / 10, c * 3, c + 2, c * 4, c / 4):
        add(v)
    return [fmt(v) + unit for v in vals[:3]]

def fact_q(rng, subj, tab):
    chapter, fwd, rev, items = tab
    k = rng.choice(list(items))
    vals = list(items.values())
    if rev and rng.random() < 0.5 and vals.count(items[k]) == 1:
        stem = rev.format(v=items[k]); correct = k
        pool = [x for x in items if x != k]
        expl = f"{k} corresponds to: {items[k]}."
    else:
        stem = fwd.format(k=k); correct = items[k]
        pool = [x for x in set(vals) if x != correct]
        expl = f"{k} - {items[k]}."
    if len(pool) < 3:
        return None
    return build(rng, subj, chapter, "easy", stem, correct, rng.sample(pool, 3), expl)

# ---------------------------------------------------------------- PHYSICS
def p_kin(rng):
    u = rng.choice(range(0, 21, 2)); a = rng.randint(1, 10); t = rng.randint(2, 10)
    s = u * t + a * t * t / 2
    start = "A body starts from rest" if u == 0 else f"A body moving with initial velocity {u} m/s"
    stem = f"{start} and has uniform acceleration {a} m/s². The distance covered in {t} s is:"
    return build(rng, "Physics", "Kinematics", "medium", stem, fmt(s) + " m",
                 [x + " m" for x in nums(s, [u*t + a*t*t, (u + a*t) * t, u*t + a*t/2])],
                 f"s = ut + ½at² = {u}×{t} + ½×{a}×{t}² = {fmt(s)} m")

def p_vel(rng):
    u = rng.randint(0, 20); a = rng.randint(1, 8); t = rng.randint(2, 12); v = u + a * t
    stem = f"A particle with initial speed {u} m/s accelerates uniformly at {a} m/s² for {t} s. Its final speed is:"
    return build(rng, "Physics", "Kinematics", "easy", stem, fmt(v) + " m/s",
                 [x + " m/s" for x in nums(v, [u + a, a * t, u * t])], f"v = u + at = {u} + {a}×{t} = {v} m/s")

def p_ohm(rng):
    R = rng.choice([2, 4, 5, 10, 20, 25, 50]); I = rng.choice([0.5, 1, 2, 3, 4, 5]); V = R * I
    stem = f"A resistor of {R} Ω carries a current of {fmt(I)} A. The potential difference across it is:"
    return build(rng, "Physics", "Current Electricity", "easy", stem, fmt(V) + " V",
                 [x + " V" for x in nums(V, [R / I, R + I, V * 2])], f"V = IR = {fmt(I)}×{R} = {fmt(V)} V")

def p_work(rng):
    F = rng.choice([10, 20, 40, 50, 100]); d = rng.randint(2, 15); W = F * d / 2
    stem = f"A force of {F} N acts at 60° to the displacement of {d} m. The work done is:"
    return build(rng, "Physics", "Work, Energy and Power", "medium", stem, fmt(W) + " J",
                 [x + " J" for x in nums(W, [F * d, F * d * 0.866, F * d / 4])],
                 f"W = Fd cosθ = {F}×{d}×cos60° = {fmt(W)} J")

def p_ke(rng):
    m = rng.choice([1, 2, 4, 5, 10, 20]); v = rng.randint(2, 20); K = m * v * v / 2
    stem = f"The kinetic energy of a {m} kg body moving at {v} m/s is:"
    return build(rng, "Physics", "Work, Energy and Power", "easy", stem, fmt(K) + " J",
                 [x + " J" for x in nums(K, [m * v * v, m * v, m * v / 2])], f"K = ½mv² = ½×{m}×{v}² = {fmt(K)} J")

def p_par(rng):
    R1, R2 = rng.choice([(3, 6), (4, 12), (6, 12), (10, 15), (20, 30), (12, 24), (15, 30), (6, 3), (12, 4)])
    Rp = R1 * R2 / (R1 + R2)
    stem = f"Two resistors of {R1} Ω and {R2} Ω are connected in parallel. The equivalent resistance is:"
    return build(rng, "Physics", "Current Electricity", "medium", stem, fmt(Rp) + " Ω",
                 [x + " Ω" for x in nums(Rp, [R1 + R2, (R1 + R2) / 2, R1 * R2])], f"1/R = 1/{R1} + 1/{R2} → R = {fmt(Rp)} Ω")

def p_lens(rng):
    f = rng.choice([10, 20, 25, 40, 50, 100]); P = 100 / f
    stem = f"The power of a convex lens of focal length {f} cm is:"
    return build(rng, "Physics", "Ray Optics", "easy", stem, fmt(P) + " D",
                 [x + " D" for x in nums(P, [f, 1 / f, P * 10])], f"P = 1/f(m) = 100/{f} = {fmt(P)} D")

def p_mom(rng):
    m = rng.choice([0.5, 1, 2, 3, 5, 10]); v = rng.choice([2, 4, 5, 10, 20]); p = m * v
    stem = f"The momentum of a {fmt(m)} kg body moving with velocity {v} m/s is:"
    return build(rng, "Physics", "Laws of Motion", "easy", stem, fmt(p) + " kg m/s",
                 [x + " kg m/s" for x in nums(p, [m + v, v / m, p * p])], f"p = mv = {fmt(m)}×{v} = {fmt(p)} kg m/s")

def p_energy_bill(rng):
    P = rng.choice([40, 60, 100, 500, 1000, 1500, 2000]); h = rng.choice([2, 4, 5, 10, 20]); E = P * h / 1000
    stem = f"A {P} W appliance runs for {h} hours. The energy consumed (in kWh) is:"
    return build(rng, "Physics", "Current Electricity", "easy", stem, fmt(E) + " kWh",
                 [x + " kWh" for x in nums(E, [P * h, E * 10, E / 10])], f"E = P×t = {P}×{h}/1000 = {fmt(E)} kWh")

def p_press(rng):
    F = rng.choice([100, 200, 500, 1000, 2000]); A = rng.choice([0.5, 1, 2, 4, 5, 10]); P = F / A
    stem = f"A force of {F} N acts normally on an area of {fmt(A)} m². The pressure is:"
    return build(rng, "Physics", "Mechanical Properties of Fluids", "easy", stem, fmt(P) + " Pa",
                 [x + " Pa" for x in nums(P, [F * A, F + A, P * 10])], f"P = F/A = {F}/{fmt(A)} = {fmt(P)} Pa")

def p_wave(rng):
    f = rng.choice([50, 100, 200, 250, 500, 1000]); lam = rng.choice([0.2, 0.5, 1, 2, 4]); v = f * lam
    stem = f"A wave of frequency {f} Hz has wavelength {fmt(lam)} m. Its speed is:"
    return build(rng, "Physics", "Waves", "easy", stem, fmt(v) + " m/s",
                 [x + " m/s" for x in nums(v, [f / lam, f + lam, lam / f])], f"v = fλ = {f}×{fmt(lam)} = {fmt(v)} m/s")

def p_heat(rng):
    m = rng.choice([0.5, 1, 2, 3, 5]); dT = rng.choice([5, 10, 20, 25, 40]); Q = m * 4200 * dT
    stem = f"Heat required to raise the temperature of {fmt(m)} kg of water by {dT} °C (c = 4200 J/kg·K) is:"
    return build(rng, "Physics", "Thermal Properties of Matter", "medium", stem, fmt(Q) + " J",
                 [x + " J" for x in nums(Q, [Q / 1000, Q * 10, m * dT])], f"Q = mcΔT = {fmt(m)}×4200×{dT} = {fmt(Q)} J")

def p_force(rng):
    m = rng.choice([1, 2, 5, 10, 20, 50]); a = rng.randint(1, 12); F = m * a
    stem = f"The force required to give a mass of {m} kg an acceleration of {a} m/s² is:"
    return build(rng, "Physics", "Laws of Motion", "easy", stem, fmt(F) + " N",
                 [x + " N" for x in nums(F, [m + a, m / a, a / m])], f"F = ma = {m}×{a} = {F} N")

def p_pe(rng):
    m = rng.choice([1, 2, 5, 10, 50]); h = rng.choice([2, 5, 10, 20, 50]); U = m * 10 * h
    stem = f"The gravitational potential energy of a {m} kg body at height {h} m (g = 10 m/s²) is:"
    return build(rng, "Physics", "Work, Energy and Power", "easy", stem, fmt(U) + " J",
                 [x + " J" for x in nums(U, [U / 2, U / 10, m * h])], f"U = mgh = {m}×10×{h} = {U} J")

def p_photon(rng):
    lam = rng.choice([124, 200, 248, 310, 400, 500, 620]); E = 1240 / lam
    stem = f"The energy of a photon of wavelength {lam} nm is (hc = 1240 eV·nm):"
    return build(rng, "Physics", "Dual Nature of Radiation and Matter", "medium", stem, fmt(E) + " eV",
                 [x + " eV" for x in nums(E, [lam / 1240, E * 10, E / 10])], f"E = hc/λ = 1240/{lam} = {fmt(E)} eV")

def p_capacitor(rng):
    C = rng.choice([2, 4, 5, 10, 20]); V = rng.choice([5, 10, 12, 20, 50]); U = C * V * V / 2
    stem = f"Energy stored in a {C} μF capacitor charged to {V} V is:"
    return build(rng, "Physics", "Electrostatics", "medium", stem, fmt(U) + " μJ",
                 [x + " μJ" for x in nums(U, [C * V * V, C * V, U / 2])], f"U = ½CV² = ½×{C}×{V}² = {fmt(U)} μJ")

PHY_UNITS = ("Physics", {"Force": "Newton", "Pressure": "Pascal", "Energy": "Joule", "Power": "Watt",
    "Frequency": "Hertz", "Magnetic flux density": "Tesla", "Capacitance": "Farad", "Inductance": "Henry",
    "Electrical resistance": "Ohm", "Electric charge": "Coulomb", "Magnetic flux": "Weber",
    "Activity of a radioactive source": "Becquerel"})
PHY_FACTS = [
    ("Units", "The SI unit of {k} is:", "Which quantity has the SI unit {v}?",
     {"Force": "newton", "Pressure": "pascal", "Energy": "joule", "Power": "watt", "Frequency": "hertz",
      "Magnetic flux density": "tesla", "Capacitance": "farad", "Inductance": "henry",
      "Electrical resistance": "ohm", "Electric charge": "coulomb", "Magnetic flux": "weber",
      "Activity of a radioactive source": "becquerel", "Luminous intensity": "candela"}),
    ("Modern Physics", "{k} is associated with:", "Who is associated with {v}?",
     {"Michael Faraday": "electromagnetic induction", "Hans Oersted": "magnetic effect of electric current",
      "James Clerk Maxwell": "electromagnetic wave theory", "Heinrich Hertz": "experimental production of EM waves",
      "Max Planck": "quantum hypothesis of radiation", "Albert Einstein": "explanation of the photoelectric effect",
      "Thomas Young": "double-slit interference of light", "Arthur Compton": "scattering of X-rays by electrons",
      "Davisson and Germer": "electron diffraction", "Archimedes": "the principle of buoyancy",
      "Robert Millikan": "oil-drop determination of electron charge", "J. J. Thomson": "discovery of the electron"}),
]
PHY = [p_kin, p_vel, p_ohm, p_work, p_ke, p_par, p_lens, p_mom, p_energy_bill, p_press, p_wave, p_heat,
       p_force, p_pe, p_photon, p_capacitor]
PHY_ALL = PHY + [lambda r, t=t: fact_q(r, "Physics", t) for t in PHY_FACTS]

# ---------------------------------------------------------------- CHEMISTRY
MM = {"H₂O": 18, "CO₂": 44, "NaCl": 58.5, "CaCO₃": 100, "NaOH": 40, "H₂SO₄": 98, "HCl": 36.5,
      "NH₃": 17, "CH₄": 16, "O₂": 32, "KOH": 56, "Na₂CO₃": 106}

def c_mole(rng):
    s = rng.choice(list(MM)); k = rng.choice([0.1, 0.2, 0.25, 0.5, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12]); m = MM[s] * k
    stem = f"The number of moles in {fmt(m)} g of {s} (molar mass = {fmt(MM[s])} g/mol) is:"
    return build(rng, "Chemistry", "Some Basic Concepts of Chemistry", "easy", stem, fmt(k),
                 nums(k, [m * MM[s], MM[s] / m if m else 1, k * 2]), f"n = m/M = {fmt(m)}/{fmt(MM[s])} = {fmt(k)}")

def c_molarity(rng):
    n = rng.choice([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]); V = rng.choice([0.1, 0.2, 0.25, 0.4, 0.5, 0.8, 1, 1.5, 2, 2.5, 4, 5]); M = n / V
    stem = f"{fmt(n)} mol of a solute is dissolved to make {fmt(V)} L of solution. The molarity is:"
    return build(rng, "Chemistry", "Solutions", "easy", stem, fmt(M) + " M",
                 [x + " M" for x in nums(M, [n * V, M * 10, M / 10])], f"M = n/V = {fmt(n)}/{fmt(V)} = {fmt(M)} M")

def c_massmol(rng):
    s = rng.choice(["NaOH", "KOH", "NaCl", "HCl", "Na₂CO₃", "H₂SO₄"]); M = rng.choice([0.05, 0.1, 0.2, 0.25, 0.5, 1, 1.5, 2, 3])
    V = rng.choice([0.1, 0.25, 0.5, 1, 1.5, 2, 3, 5]); m = M * V * MM[s]
    stem = f"The mass of {s} (molar mass {fmt(MM[s])} g/mol) required to prepare {fmt(V)} L of {fmt(M)} M solution is:"
    return build(rng, "Chemistry", "Solutions", "medium", stem, fmt(m) + " g",
                 [x + " g" for x in nums(m, [m * 2, m / 2, M * V])], f"m = M×V×Mw = {fmt(M)}×{fmt(V)}×{fmt(MM[s])} = {fmt(m)} g")

def c_ph(rng):
    n = rng.randint(1, 13)
    if rng.random() < 0.5:
        stem = f"The pH of a 10⁻{n} M solution of a strong monoprotic acid (neglect water ionisation) is:"
        ans = n
        expl = f"pH = −log[H⁺] = {n}"
        if n > 6:
            return None
    else:
        stem = f"The pH of a 10⁻{n} M NaOH solution (neglect water ionisation) is:"
        if n > 6:
            return None
        ans = 14 - n
        expl = f"pOH = {n}, pH = 14 − {n} = {ans}"
    return build(rng, "Chemistry", "Equilibrium", "medium", stem, str(ans),
                 [str(x) for x in (14 - ans, ans + 1, ans - 1, 7)], expl)

def c_molecules(rng):
    n = rng.choice([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10])
    stem = f"The number of molecules in {fmt(n)} mol of a gas is (Nₐ = 6.022×10²³):"
    c = f"{fmt(n * 6.022)}×10²³"
    w = [f"{fmt(n * 6.022)}×10²²", f"{fmt(n * 6.022)}×10²⁴", f"{fmt(n * 6.022)}×10²¹"]
    return build(rng, "Chemistry", "Some Basic Concepts of Chemistry", "easy", stem, c, w, "N = n × Nₐ")

def c_stp(rng):
    n = rng.choice([0.1, 0.2, 0.25, 0.5, 1, 1.5, 2, 3, 4, 5, 6, 8]); V = n * 22.4
    stem = f"The volume occupied by {fmt(n)} mol of an ideal gas at STP (0 °C, 1 atm) is:"
    return build(rng, "Chemistry", "States of Matter", "easy", stem, fmt(V) + " L",
                 [x + " L" for x in nums(V, [n * 24.0, n * 2.24, V * 2])], f"V = n × 22.4 L = {fmt(V)} L")

def c_dil(rng):
    M1 = rng.choice([1, 2, 4, 6, 8, 10, 12, 18]); V1 = rng.choice([20, 25, 50, 100, 150, 200, 250, 500]); f = rng.choice([2, 4, 5, 10, 20])
    V2 = V1 * f; M2 = M1 / f
    stem = f"{V1} mL of {M1} M HCl is diluted with water to {V2} mL. The new molarity is:"
    return build(rng, "Chemistry", "Solutions", "medium", stem, fmt(M2) + " M",
                 [x + " M" for x in nums(M2, [M1 * f, M1 - f, M2 * 2])], f"M₁V₁ = M₂V₂ → M₂ = {M1}×{V1}/{V2} = {fmt(M2)} M")

ELEM = {"C": (6, 12), "N": (7, 14), "O": (8, 16), "Na": (11, 23), "Mg": (12, 24), "Al": (13, 27),
        "Cl": (17, 35), "K": (19, 39), "Ca": (20, 40), "Fe": (26, 56)}

def c_nuc(rng):
    e = rng.choice(list(ELEM)); Z, A = ELEM[e]; kind = rng.choice(["n", "p", "A"])
    if kind == "n":
        stem = f"An atom of {e} has atomic number {Z} and mass number {A}. The number of neutrons is:"; c = A - Z
        cands = [Z, A, A + Z]
    elif kind == "p":
        stem = f"An atom of {e} has mass number {A} and {A - Z} neutrons. Its atomic number is:"; c = Z
        cands = [A, A - Z, A + Z]
    else:
        stem = f"An atom of {e} has {Z} protons and {A - Z} neutrons. Its mass number is:"; c = A
        cands = [Z, A - Z, A - 1]
    return build(rng, "Chemistry", "Structure of Atom", "easy", stem, str(c), nums(c, cands), "A = Z + N")

def c_halflife(rng):
    N0 = rng.choice([16, 32, 64, 100, 128, 200, 256, 640]); k = rng.choice([1, 2, 3, 4]); th = rng.choice([2, 5, 10, 20, 30])
    N = N0 / 2 ** k
    stem = f"A radioactive sample initially has {N0} g. After {k * th} years ({th}-year half-life), the mass left is:"
    return build(rng, "Chemistry", "Chemical Kinetics", "medium", stem, fmt(N) + " g",
                 [x + " g" for x in nums(N, [N0 / (2 * k), N0 / k, N0 / 2 ** (k + 1), N0 / 2 ** (k - 1)])],
                 f"N = N₀/2^{k} = {fmt(N)} g")

def c_boyle(rng):
    P1 = rng.choice([1, 2, 3, 4, 5, 6]); V1 = rng.choice([4, 6, 8, 10, 12, 16, 20, 24]); f = rng.choice([2, 4, 5])
    P2 = P1 * f; V2 = V1 / f
    stem = f"A gas occupies {V1} L at {P1} atm. At constant temperature, its volume at {P2} atm is:"
    return build(rng, "Chemistry", "States of Matter", "easy", stem, fmt(V2) + " L",
                 [x + " L" for x in nums(V2, [V1 * f, V1 + f, V1 - f])], "P₁V₁ = P₂V₂")

def c_atoms(rng):
    mol = {"H₂O": 3, "CO₂": 3, "CH₄": 5, "NH₃": 4, "H₂SO₄": 7, "O₂": 2, "P₄": 4, "S₈": 8, "C₆H₁₂O₆": 24, "HCl": 2}
    s = rng.choice(list(mol)); n = rng.choice([0.1, 0.2, 0.25, 0.5, 1, 1.5, 2, 3, 4]); a = mol[s] * n
    stem = f"The total number of atoms in {fmt(n)} mol of {s} is:"
    return build(rng, "Chemistry", "Some Basic Concepts of Chemistry", "medium", stem, f"{fmt(a)} Nₐ",
                 [x + " Nₐ" for x in nums(a, [n, mol[s], a * 2])], f"atoms = {fmt(n)} × {mol[s]} × Nₐ")

def c_shell(rng):
    n = rng.randint(1, 6); kind = rng.choice(["e", "o"])
    stem = (f"The maximum number of electrons in the shell with principal quantum number n = {n} is:" if kind == "e"
            else f"The total number of orbitals in the shell with principal quantum number n = {n} is:")
    c = 2 * n * n if kind == "e" else n * n
    return build(rng, "Chemistry", "Structure of Atom", "easy", stem, str(c),
                 nums(c, [n * n if kind == "e" else 2 * n * n, 2 * n, n + 1, 2 * n + 2]), "2n² electrons; n² orbitals")

OX = [("Mn in KMnO₄", 7), ("Cr in K₂Cr₂O₇", 6), ("S in H₂SO₄", 6), ("N in HNO₃", 5), ("Cl in HClO₄", 7),
      ("P in H₃PO₄", 5), ("Mn in MnO₂", 4), ("S in Na₂S₂O₃", 2), ("C in CO₂", 4), ("Fe in Fe₂O₃", 3), ("N in NH₃", -3)]

def c_ox(rng):
    s, v = rng.choice(OX)
    stem = f"The oxidation state of {s} is:"
    f = lambda x: ("+" + str(x)) if x > 0 else str(x)
    pool = [x for x in (-3, -2, 1, 2, 3, 4, 5, 6, 7) if x != v]
    return build(rng, "Chemistry", "Redox Reactions", "medium", stem, f(v), [f(x) for x in rng.sample(pool, 3)],
                 "Balance charges using known oxidation states of other atoms.")

CHE_FACTS = [
    ("Chemical Bonding", "The hybridisation of the central atom in {k} is:", None,
     {"CH₄": "sp³", "C₂H₄": "sp²", "C₂H₂": "sp", "BF₃": "sp²", "NH₃": "sp³", "BeCl₂": "sp", "SF₆": "sp³d²",
      "PCl₅": "sp³d", "H₂O": "sp³", "CO₂": "sp"}),
    ("Chemical Bonding", "The shape of the {k} molecule is:", "Which molecule has {v} geometry?",
     {"CH₄": "tetrahedral", "NH₃": "trigonal pyramidal", "H₂O": "bent (V-shaped)", "BF₃": "trigonal planar",
      "CO₂": "linear", "SF₆": "octahedral", "PCl₅": "trigonal bipyramidal", "XeF₄": "square planar"}),
    ("Chemical Compounds", "The chemical formula of {k} is:", "{v} is the formula of:",
     {"marsh gas": "CH₄", "laughing gas": "N₂O", "baking soda": "NaHCO₃", "washing soda": "Na₂CO₃·10H₂O",
      "quick lime": "CaO", "slaked lime": "Ca(OH)₂", "bleaching powder": "CaOCl₂", "gypsum": "CaSO₄·2H₂O",
      "milk of magnesia": "Mg(OH)₂", "caustic soda": "NaOH", "blue vitriol": "CuSO₄·5H₂O", "green vitriol": "FeSO₄·7H₂O"}),
    ("Structure of Atom", "{k} is associated with:", "Who is associated with {v}?",
     {"Rutherford": "nuclear model from the gold-foil experiment", "J. J. Thomson": "discovery of the electron",
      "Bohr": "quantised electron orbits in hydrogen", "Chadwick": "discovery of the neutron",
      "Heisenberg": "uncertainty principle", "Pauli": "exclusion principle", "Hund": "rule of maximum multiplicity",
      "de Broglie": "matter waves", "Millikan": "charge on the electron (oil-drop)", "Moseley": "atomic number as basis of periodic law"}),
    ("Organic Chemistry", "The functional group –{k} is characteristic of:", "Which class of compounds contains {v}?",
     {"OH": "alcohols", "CHO": "aldehydes", "COOH": "carboxylic acids", "NH₂": "amines",
      "CO– (between two carbons)": "ketones", "COOR": "esters", "CN": "nitriles"}),
]
CHE = [c_mole, c_molarity, c_massmol, c_ph, c_molecules, c_stp, c_dil, c_nuc, c_halflife, c_boyle, c_atoms, c_shell, c_ox]
CHE_ALL = CHE + [lambda r, t=t: fact_q(r, "Chemistry", t) for t in CHE_FACTS]

# ---------------------------------------------------------------- BIOLOGY
def b_chargaff(rng):
    kind = rng.choice(["AG", "GT", "ATx"])
    if kind == "AG":
        a = rng.randint(12, 38)
        stem = f"In a double-stranded DNA, adenine forms {a}% of the bases. The percentage of guanine is:"
        c = 50 - a; w = [a, 100 - 2 * a, 50 + a, 100 - a]; e = "A = T, so G = C = (100 − 2A)/2 = 50 − A"
    elif kind == "GT":
        g = rng.randint(12, 38)
        stem = f"In a double-stranded DNA, guanine forms {g}% of the bases. The percentage of thymine is:"
        c = 50 - g; w = [g, 100 - 2 * g, 2 * g, 50 + g]; e = "G = C, A = T; A + G = 50%"
    else:
        x = rng.choice(range(30, 71, 2))
        stem = f"In a double-stranded DNA, A + T makes up {x}% of the bases. The percentage of cytosine is:"
        c = (100 - x) // 2; w = [100 - x, x // 2, x, 100 - x // 2]; e = "G + C = 100 − (A+T); C = (G+C)/2"
    return build(rng, "Biology", "Molecular Basis of Inheritance", "medium", stem, f"{c}%", [f"{x}%" for x in w], e)

def b_dnalen(rng):
    bp = rng.randrange(1000, 100001, 1000); nm = bp * 0.34
    stem = f"A DNA segment has {bp} base pairs (distance between adjacent base pairs = 0.34 nm). Its length is:"
    if nm >= 10000:
        c = f"{fmt(nm / 1000)} μm"; w = [f"{fmt(nm / 100)} μm", f"{fmt(nm / 10000)} μm", f"{fmt(nm)} μm"]
    else:
        c = f"{fmt(nm)} nm"; w = [f"{fmt(nm * 10)} nm", f"{fmt(nm / 10)} nm", f"{fmt(bp)} nm"]
    return build(rng, "Biology", "Molecular Basis of Inheritance", "medium", stem, c, w, "length = bp × 0.34 nm")

def b_bact(rng):
    N0 = rng.choice([1, 2, 5, 10, 100, 500]); g = rng.choice([10, 20, 30, 60]); k = rng.randint(2, 7); t = g * k
    N = N0 * 2 ** k
    stem = f"A bacterium population of {N0} cells has a generation time of {g} min. The number of cells after {t} min is:"
    return build(rng, "Biology", "Microbes / Reproduction", "medium", stem, str(N),
                 [str(x) for x in (N0 * 2 * k, N0 * 2 ** (k + 1), N0 * 2 ** (k - 1), N0 * k * k)], f"N = N₀ × 2^{k}")

def b_pop(rng):
    N0 = rng.randrange(100, 5001, 50); B = rng.randint(10, 400); D = rng.randint(5, 300)
    I = rng.randint(0, 150); E = rng.randint(0, 150); N = N0 + B - D + I - E
    stem = (f"A population of {N0} individuals has {B} births, {D} deaths, {I} immigrants and {E} emigrants "
            f"in a year. The population size at the end of the year is:")
    return build(rng, "Biology", "Organisms and Populations", "easy", stem, str(N),
                 [str(x) for x in (N0 + B - D - I + E, N0 + B + D + I + E, N0 + B - D, N0 - B + D + I - E)],
                 "Nₜ = N₀ + [(B + I) − (D + E)]")

def b_hw(rng):
    q = rng.choice([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]); p = round(1 - q, 2)
    kind = rng.choice(["het", "hom", "dom"])
    if kind == "het":
        stem = f"In a Hardy–Weinberg population, the frequency of allele a is {fmt(q)}. The frequency of heterozygotes is:"
        c = 2 * p * q; w = [q * q, p * p, 2 * q, p * q]
    elif kind == "hom":
        stem = f"In a Hardy–Weinberg population, the frequency of allele a is {fmt(q)}. The frequency of aa individuals is:"
        c = q * q; w = [2 * p * q, p * p, q, 2 * q]
    else:
        stem = f"In a Hardy–Weinberg population, the frequency of allele A is {fmt(p)}. The frequency of AA individuals is:"
        c = p * p; w = [2 * p * q, q * q, p, 2 * p]
    c = round(c, 4); w = [round(x, 4) for x in w]
    return build(rng, "Biology", "Evolution", "medium", stem, fmt(c), [fmt(x) for x in w], "p² + 2pq + q² = 1")

CROSS = [
    ("Aa × Aa", "homozygous recessive (aa)", "1/4"), ("Aa × Aa", "heterozygous (Aa)", "1/2"),
    ("Aa × Aa", "dominant phenotype", "3/4"), ("Aa × aa", "recessive phenotype", "1/2"),
    ("AaBb × AaBb", "dominant for both traits", "9/16"), ("AaBb × AaBb", "recessive for both traits (aabb)", "1/16"),
    ("AaBb × AaBb", "genotype AABB", "1/16"), ("AaBb × AaBb", "genotype AaBb", "1/4"),
    ("AaBb × AaBb", "dominant for A and recessive for b", "3/16"), ("AaBb × aabb", "genotype aabb", "1/4"),
]

def b_cross(rng):
    cr, out, fr = rng.choice(CROSS)
    stem = f"In a cross {cr}, the fraction of offspring that are {out} is:"
    pool = [x for x in ("1/16", "3/16", "9/16", "1/4", "1/2", "3/4", "1/8", "3/8") if x != fr]
    return build(rng, "Biology", "Principles of Inheritance and Variation", "medium", stem, fr, rng.sample(pool, 3),
                 "Use Punnett square / product rule.")

def b_gamete(rng):
    loci = "AaBbCcDdEe"; n = rng.randint(3, 5); g = ""; h = 0
    for i in range(n):
        L, l = loci[2 * i], loci[2 * i + 1]
        if rng.random() < 0.6: g += L + l; h += 1
        else: g += rng.choice([L + L, l + l])
    stem = f"The number of different types of gametes produced by an individual of genotype {g} is:"
    c = 2 ** h
    return build(rng, "Biology", "Principles of Inheritance and Variation", "medium", stem, str(c),
                 nums(c, [2 ** (h + 1), max(1, 2 ** (h - 1)), 2 * h, h * h + 1]), "gametes = 2^(number of heterozygous loci)")

def b_resp(rng):
    n = rng.randint(1, 12)
    t = rng.choice([("net ATP molecules produced in glycolysis", 2), ("NADH molecules produced in glycolysis", 2),
                    ("pyruvate molecules formed", 2), ("CO₂ molecules released on complete oxidation", 6),
                    ("O₂ molecules consumed in complete aerobic oxidation", 6)])
    stem = f"When {n} glucose molecule(s) are oxidised, the number of {t[0]} is:"
    c = t[1] * n
    return build(rng, "Biology", "Respiration in Plants", "easy", stem, str(c),
                 nums(c, [c * 2, c + n, c // 2 or 1, n]), f"{t[1]} per glucose × {n}")

def b_photo(rng):
    n = rng.randint(1, 10)
    t = rng.choice([("CO₂ molecules fixed", 6), ("ATP molecules consumed in the Calvin cycle", 18),
                    ("NADPH molecules consumed in the Calvin cycle", 12), ("turns of the Calvin cycle needed", 6)])
    stem = f"For synthesis of {n} glucose molecule(s), the number of {t[0]} is:"
    c = t[1] * n
    return build(rng, "Biology", "Photosynthesis in Higher Plants", "medium", stem, str(c),
                 nums(c, [c // 2 or 1, c * 2, c + n, n * 3]), f"{t[1]} per glucose × {n}")

def b_chrom(rng):
    X = rng.choice(range(4, 48, 2)); k = rng.choice(["mit", "mei", "biv", "gam", "chr"])
    if k == "mit": stem, c = f"A diploid cell with 2n = {X} divides by mitosis. Each daughter cell has chromosomes:", X
    elif k == "mei": stem, c = f"A diploid cell with 2n = {X} undergoes meiosis. Each gamete has chromosomes:", X // 2
    elif k == "biv": stem, c = f"In a cell with 2n = {X}, the number of bivalents at metaphase I is:", X // 2
    elif k == "gam": stem, c = f"A plant has {X // 2} chromosomes in its gamete. The somatic chromosome number is:", X
    else: stem, c = f"A cell with 2n = {X} is in G₂ phase. The number of chromatids is:", 2 * X
    return build(rng, "Biology", "Cell Cycle and Cell Division", "medium", stem, str(c),
                 nums(c, [c * 2, c // 2 or 1, c + 2, X]), "Apply chromosome / chromatid counting rules.")

BIO_FACTS = [
    ("Cell: The Unit of Life", "The main function of {k} is:", "Which cell organelle is responsible for {v}?",
     {"mitochondria": "ATP production by oxidative phosphorylation", "ribosomes": "protein synthesis",
      "lysosomes": "intracellular digestion by hydrolytic enzymes", "Golgi apparatus": "packaging and secretion of materials",
      "smooth endoplasmic reticulum": "lipid synthesis and detoxification", "chloroplast": "photosynthesis",
      "nucleus": "storage of genetic material", "peroxisomes": "breakdown of fatty acids and H₂O₂ detoxification",
      "centrosome": "formation of spindle fibres in animal cells"}),
    ("Human Health and Disease", "Deficiency of {k} causes:", "Which vitamin deficiency causes {v}?",
     {"vitamin A": "night blindness", "vitamin B₁ (thiamine)": "beri-beri", "vitamin B₃ (niacin)": "pellagra",
      "vitamin C": "scurvy", "vitamin D": "rickets", "vitamin K": "delayed blood clotting",
      "vitamin B₁₂": "pernicious anaemia"}),
    ("Chemical Coordination", "{k} is secreted by:", "Which hormone is secreted by the {v}?",
     {"Insulin": "β-cells of pancreas", "Thyroxine": "thyroid gland", "Adrenaline": "adrenal medulla",
      "Growth hormone": "anterior pituitary", "Cortisol": "adrenal cortex", "Melatonin": "pineal gland",
      "Parathyroid hormone": "parathyroid gland", "Testosterone": "Leydig cells of testis",
      "Progesterone": "corpus luteum"}),
    ("Digestion and Absorption", "The substrate of {k} is:", "Which enzyme acts on {v}?",
     {"salivary amylase": "starch", "pepsin": "proteins", "lipase": "fats", "lactase": "lactose",
      "maltase": "maltose", "sucrase": "sucrose", "nuclease": "nucleic acids"}),
    ("Biology: History", "{k} is known for:", "Who is credited with {v}?",
     {"Gregor Mendel": "laws of inheritance using pea plants", "Watson and Crick": "double-helix model of DNA",
      "Robert Hooke": "coining the term 'cell'", "Schleiden and Schwann": "cell theory",
      "Carolus Linnaeus": "binomial nomenclature", "Charles Darwin": "natural selection",
      "Hugo de Vries": "mutation theory", "Louis Pasteur": "disproving spontaneous generation",
      "Alexander Fleming": "discovery of penicillin", "Robert Brown": "discovery of the nucleus",
      "Hershey and Chase": "proving DNA is the genetic material in bacteriophages",
      "Meselson and Stahl": "demonstrating semi-conservative DNA replication", "Rudolf Virchow": "'Omnis cellula e cellula'"}),
    ("Animal Kingdom", "{k} belongs to phylum:", "Which of the following belongs to phylum {v}?",
     {"Sycon": "Porifera", "Hydra": "Cnidaria", "Taenia": "Platyhelminthes", "Ascaris": "Aschelminthes",
      "Pheretima": "Annelida", "Periplaneta": "Arthropoda", "Pila": "Mollusca", "Asterias": "Echinodermata",
      "Balanoglossus": "Hemichordata"}),
]
BIO_NUM = [
    ("Human Physiology", "The number of cranial nerve pairs in humans is:", 12),
    ("Human Physiology", "The number of cervical vertebrae in a human is:", 7),
    ("Human Physiology", "The number of bones in an adult human skeleton is:", 206),
    ("Human Genetics", "The number of pairs of autosomes in a human is:", 22),
    ("Human Genetics", "The number of chromosomes in a human gamete is:", 23),
    ("Molecular Biology", "The number of codons that code for amino acids is:", 61),
    ("Molecular Biology", "The total number of codons in the genetic code is:", 64),
    ("Molecular Biology", "The number of stop (nonsense) codons is:", 3),
    ("Molecular Biology", "The number of base pairs per turn in B-DNA is:", 10),
    ("Genetics", "The diploid chromosome number of Drosophila melanogaster is:", 8),
    ("Genetics", "The diploid chromosome number of garden pea (Pisum sativum) is:", 14),
    ("Respiration", "The net gain of ATP per glucose in glycolysis is:", 2),
]

def b_num(rng):
    ch, stem, c = rng.choice(BIO_NUM)
    return build(rng, "Biology", ch, "easy", stem, str(c), nums(c, [c * 2, c // 2 or 1, c + 1, c - 1, c + 2]), "Standard NCERT fact.")

BIO = [b_chargaff, b_dnalen, b_bact, b_pop, b_hw, b_cross, b_gamete, b_resp, b_photo, b_chrom, b_num]
BIO_ALL = BIO + [lambda r, t=t: fact_q(r, "Biology", t) for t in BIO_FACTS]

# ---------------------------------------------------------------- fingerprints / dataset
def fingerprint(q):
    opts = "|".join(norm(v) for _, v in sorted(q["options"].items()))
    return hashlib.sha256((norm(q["question"]) + "||" + opts).encode()).hexdigest()

def fingerprint_unordered(q):
    opts = "|".join(sorted(norm(v) for v in q["options"].values()))
    return hashlib.sha256((norm(q["question"]) + "||" + opts).encode()).hexdigest()

def generate(n=3000, seed=42):
    rng = random.Random(seed)
    plan = [("PHY", PHY_ALL), ("CHE", CHE_ALL), ("BIO", BIO_ALL)]
    per = n // 3; out = []
    for pref, gens in plan:
        seen, qs, tries = set(), [], 0
        while len(qs) < per and tries < per * 300:
            tries += 1
            q = rng.choice(gens)(rng)
            if not q: continue
            k = norm(q["question"])
            if k in seen: continue
            seen.add(k); qs.append(q)
        if len(qs) < per:
            print(f"[warn] {pref}: only {len(qs)} unique questions possible (wanted {per})", file=sys.stderr)
        rng.shuffle(qs)
        for i, q in enumerate(qs, 1):
            q = {"id": f"{pref}-{i:04d}", **q}
            q["source_hash"] = fingerprint(q)
            out.append(q)
    return out

# ---------------------------------------------------------------- checker
NUM_RE = re.compile(r"\d+(?:\.\d+)?")

def sim(a, b):
    if fuzz: return fuzz.ratio(a, b) / 100
    sm = SequenceMatcher(None, a, b)
    if sm.real_quick_ratio() < 0.6 or sm.quick_ratio() < 0.6: return 0.0
    return sm.ratio()

def check_one(c, ref, idx_exact, idx_unord, threshold=0.85):
    fp = fingerprint(c)
    if fp in idx_exact:
        r = idx_exact[fp]
        ct = c["options"].get(c.get("answer"))
        if c.get("answer") is not None and (ct is None or norm(ct) != norm(r["answer_text"])):
            return {"status": "MODIFIED", "ref_id": r["id"], "similarity": 1.0, "changes": ["correct answer"]}
        return {"status": "UNCHANGED", "ref_id": r["id"]}
    r = idx_unord.get(fingerprint_unordered(c))
    if r:
        ct = c["options"].get(c.get("answer"))
        same = ct is not None and norm(ct) == norm(r["answer_text"])
        return {"status": "REORDERED_OPTIONS", "ref_id": r["id"], "answer_text_same": same}
    cq = norm(c["question"]); best, bs = None, 0.0
    for r in ref:
        s = sim(cq, norm(r["question"]))
        if s > bs: best, bs = r, s
    if best is not None and bs >= threshold:
        ch = []
        if norm(c["question"]) != norm(best["question"]):
            ch.append("question text")
            a, b = NUM_RE.findall(c["question"]), NUM_RE.findall(best["question"])
            if a != b: ch.append(f"numbers in stem: {b} -> {a}")
        if sorted(norm(v) for v in c["options"].values()) != sorted(norm(v) for v in best["options"].values()):
            ch.append("options")
        ct = c["options"].get(c.get("answer"))
        if ct is not None and norm(ct) != norm(best["answer_text"]):
            ch.append("correct answer")
        return {"status": "MODIFIED", "ref_id": best["id"], "similarity": round(bs, 3), "changes": ch}
    return {"status": "NEW", "closest_ref": best["id"] if best else None, "similarity": round(bs, 3)}

def cmd_check(a):
    ref = json.load(open(a.ref, encoding="utf-8"))
    inc = json.load(open(a.incoming, encoding="utf-8"))
    if isinstance(inc, dict): inc = [inc]
    ie = {fingerprint(r): r for r in ref}; iu = {fingerprint_unordered(r): r for r in ref}
    rep = []
    for i, q in enumerate(inc):
        res = check_one(q, ref, ie, iu, a.threshold)
        res["incoming_index"] = i; rep.append(res)
    summary = Counter(r["status"] for r in rep)
    print("Summary:", dict(summary))
    for r in rep:
        if r["status"] != "UNCHANGED": print(r)
    if a.out:
        json.dump({"summary": summary, "results": rep}, open(a.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        print("Report written to", a.out)

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    g = sp.add_parser("generate"); g.add_argument("--n", type=int, default=3000)
    g.add_argument("--seed", type=int, default=42); g.add_argument("--out", default="neet_reference.json")
    c = sp.add_parser("check"); c.add_argument("incoming"); c.add_argument("--ref", default="neet_reference.json")
    c.add_argument("--threshold", type=float, default=0.85); c.add_argument("--out")
    s = sp.add_parser("stats"); s.add_argument("file")
    a = p.parse_args()
    if a.cmd == "generate":
        data = generate(a.n, a.seed)
        json.dump(data, open(a.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        print(f"Wrote {len(data)} questions to {a.out}")
    elif a.cmd == "check":
        cmd_check(a)
    else:
        d = json.load(open(a.file, encoding="utf-8"))
        print(len(d), "questions"); print(Counter(q["subject"] for q in d)); print(Counter(q["chapter"] for q in d))

if __name__ == "__main__":
    main()
