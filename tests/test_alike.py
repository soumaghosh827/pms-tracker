from pmsgains.securities_panel import alike


def test_alike_pairs_names_of_one_company_only():
    names = ["Abc Industries Ltd", "Abc Industries Limited bonus11", "Xyz Finance Ltd", "Pqr Pharma Ltd"]
    securities = [{"id": f"S{i:03d}", "names": [n]} for i, n in enumerate(names, start=1)]
    assert alike(securities) == [["S001", "S002"]]
