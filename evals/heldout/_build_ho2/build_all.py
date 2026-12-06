"""Run every WP-HO2 builder in order, then write the manifest."""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
import b_spec, b_time_vendor, b_vendor, b_bids, b_commercial, b_t3docs, b_results
for mod, fns in ((b_spec, ["build_sre", "build_srb", "build_rfq", "build_bqr"]), (b_time_vendor, ["build_plb"]),
                 (b_vendor, ["build_sds", "build_srm"]), (b_bids, ["build_bex", "build_bmc", "build_ctr"]),
                 (b_commercial, ["build_qpr", "build_ddm", "build_itm"]), (b_t3docs, ["build_ese", "build_aac", "build_cc", "build_coo"]),
                 (b_results, ["build_srd", "build_amw", "build_nb"])):
    for f in fns:
        getattr(mod, f)()
        print("built", f, flush=True)
