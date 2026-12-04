from app import seed


def test_seed_files_parse():
    data = seed.load_seed_files()
    assert len(data["categories"]) >= 1
    assert len(data["sellers"]) >= 1
    assert len(data["keywords"]) >= 1
