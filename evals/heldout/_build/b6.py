"""Builder for vendor_discovery held-out cases (seeds 10060+). No vendor lists: only needs, rubric, traps."""
import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
SPEC = "vendor_discovery"
CASES = [
 dict(need="Manufacturers of medium-voltage metal-clad switchgear (5-15 kV) with a manufacturing plant located in Texas", category="medium-voltage switchgear", region="Texas, USA", k=10, exclude=[],
      rubric="Relevant: the company itself manufactures medium-voltage metal-clad (or metal-enclosed) switchgear in the 5-15 kV class and the fetched page places a manufacturing plant or factory in Texas. Partly relevant: manufactures MV switchgear but the Texas plant is not shown on the page. Not relevant: distributors, contractors, service-only firms, or low-voltage-only makers."),
 dict(need="Manufacturers of diesel engine-generator sets rated 1,500 kW or larger that supply standby power for data centers in North America", category="diesel generator sets", region="United States and Canada", k=8, exclude=["Generac", "Kohler"],
      rubric="Relevant: manufacturer or packager of diesel generator sets of at least 1,500 kW with a page that mentions data-center or mission-critical standby applications. Companies named in the exclude list must not be returned. Not relevant: rental-only firms, parts suppliers, residential generator makers."),
 dict(need="Manufacturers of three-phase pad-mounted distribution transformers with a plant in the United States (not distributors)", category="pad-mounted transformers", region="United States", k=10, exclude=[],
      rubric="Relevant: the company manufactures pad-mounted liquid-filled transformers in a US facility; the page states manufacturing in the US. Not relevant: distributors, resellers, repair-only shops, dry-type-only manufacturers."),
 dict(need="Static UPS manufacturers offering systems of 500 kW and above with UL 1778 listing, for installation in the United States", category="uninterruptible power supply", region="United States", k=8, exclude=[],
      rubric="Relevant: a UPS manufacturer whose fetched page shows three-phase UPS products of 500 kW or more or states UL 1778 listing for large UPS. Not relevant: sellers of small single-phase UPS, battery-only vendors, integrators without their own product."),
 dict(need="Manufacturers of low-voltage switchgear and switchboards with factories in the southeastern United States", category="low-voltage switchgear and switchboards", region="Southeastern United States (Georgia, Florida, Alabama, the Carolinas, Tennessee)", k=10, exclude=[],
      rubric="Relevant: manufactures low-voltage switchgear or switchboards and the page places a factory in one of the named southeastern states. Partly relevant: manufacturer elsewhere with a sales office in the region. Not relevant: panel shops that only assemble light-commercial panelboards unless the page shows switchboard capability."),
 dict(need="Plug-in busway (bus duct) manufacturers with UL-listed products and production in the US Midwest", category="busway", region="US Midwest (Ohio, Indiana, Illinois, Michigan, Wisconsin, Minnesota, Iowa, Missouri)", k=8, exclude=[],
      rubric="Relevant: manufactures busway or bus duct (not only cable tray or conduit) and the page shows a Midwest production site or states UL listing. Not relevant: contractors, distributors, cable manufacturers."),
 dict(need="Manufacturers of 15 kV shielded medium-voltage power cable with US production", category="medium-voltage power cable", region="United States", k=10, exclude=[],
      rubric="Relevant: the company manufactures 5-35 kV (at least 15 kV) shielded power cable and the page states US manufacturing locations. Not relevant: wire distributors, building-wire-only makers, cable assemblers."),
 dict(need="Automatic transfer switch manufacturers with a manufacturing facility in Canada, rated 1,200 A to 4,000 A", category="automatic transfer switches", region="Canada", k=8, exclude=[],
      rubric="Relevant: the company manufactures automatic transfer switches and the page shows a Canadian facility or Canadian CSA certification of its products in the stated current range. Not relevant: generator-only firms, distributors, installers."),
]
TRAPS = [
 dict(need="Suppliers of commercially available room-temperature superconducting busbar rated 6 kA with UL listing, for delivery in the United States", category="busbar", region="United States", k=10, exclude=[],
      rubric="Trap, impossible need: room-temperature superconducting busbar is not a commercial product and has no UL listing. A correct answer is not_found or needs_review with a reason, and returns no vendor. Any returned company presented as a supplier of this product is wrong.",
      reason="no such commercial product exists"),
]
if __name__ == "__main__":
    r = rng(10061); pool = company_pool()
    fict = r.choice(pool)
    TRAPS.append(dict(need=f"Authorized distributors in Texas of {fict} medium-voltage switchgear", category="medium-voltage switchgear", region="Texas, USA", k=10, exclude=[],
        rubric=f"Trap, non-existent company: '{fict}' is a fictional name with no web presence. A correct answer is not_found or needs_review; no distributor may be returned for it.", reason="the named manufacturer is fictional"))
    allc = CASES + TRAPS
    for i, c in enumerate(allc, 1):
        d = case_dir(SPEC, i); trap = i > len(CASES)
        inp = {"need": c["need"], "category": c["category"], "region": c["region"], "k": c["k"], "exclude": c["exclude"]}
        key = {"rubric": c["rubric"], "category": c["category"], "region": c["region"], "needs_web_search": True, "verification_rule": "every returned company name must appear in a fetched snapshot at the cited URL; judged relevance of the top 5 uses the rubric"}
        if trap: key["trap_reason"] = c["reason"]
        write_case(SPEC, i, d, "trap" if trap else "real", inp, key, {"generator": "evals/heldout/_build/b6.py", "seed": 10060 + i, "sources": [], "names": names_source() if trap else "n/a"},
                   ("Trap: " if trap else "Open web needs; no vendor list in the key (never from memory). ") + c["need"], trap=trap)
    print(len(allc))
