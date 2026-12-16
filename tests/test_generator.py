from ml.generation.generator import GeneratorConfig, generate


def test_generator_is_deterministic_and_complete():
    a = generate(GeneratorConfig(seed=7, n_normal_referrals=1500, n_members=2000))
    b = generate(GeneratorConfig(seed=7, n_normal_referrals=1500, n_members=2000))
    assert a["claims"].equals(b["claims"])
    for t in ["claims", "providers", "members", "facilities", "referrals", "relationships", "investigations",
              "locations", "ground_truth_providers", "ground_truth_claims"]:
        assert len(a[t]) > 0, t


def test_provider_count_is_configurable():
    t = generate(GeneratorConfig(n_providers=300, n_normal_referrals=1200, n_members=2000))
    assert len(t["providers"]) == 300


def test_demo_dataset_contains_required_scenarios(demo_tables):
    gt = demo_tables["ground_truth_providers"]
    scen = set(";".join(gt.scenarios.dropna()).split(";"))
    for s in ["duplicate_billing", "excessive_utilization", "upcoding", "unbundling", "phantom_services",
              "impossible_timing", "referral_concentration", "shared_ownership", "rapid_growth"]:
        assert s in scen, s
    ring = gt[gt.network_id == "NET-DEMO-01"].provider_id.tolist()
    assert ring == ["P0101", "P0102", "P0103"]
    assert gt.borderline.sum() >= 10          # hard negatives exist
    assert set(demo_tables["investigations"].provider_id) >= {"P0102"}  # prior ring investigation


def test_demo_ring_volume_and_referral_concentration(demo_tables):
    c, p, r = demo_tables["claims"], demo_tables["providers"], demo_tables["referrals"]
    vol = c.groupby("provider_id").size().rename("n").reset_index().merge(p, on="provider_id")
    vol["ratio"] = vol.n / vol.groupby("specialty").n.transform("median")
    ratio = dict(zip(vol.provider_id, vol.ratio))
    assert ratio["P0102"] >= 4 and ratio["P0103"] >= 3
    out = r[r.referring_provider_id == "P0101"]
    assert (out.receiving_provider_id == "P0102").mean() >= 0.8


def test_no_real_identifiers_and_synthetic_codes(demo_tables):
    codes = set(demo_tables["claims"].procedure_code)
    assert all(not c.isdigit() for c in codes)  # synthetic codes, not real CPT numbers
