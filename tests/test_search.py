from jobradar.search import Filters, _where, resume_keyword_query, rrf


def test_rrf_rewards_items_found_by_both():
    keyword = [1, 2, 3]
    vector = [3, 4, 1]
    fused = [doc for doc, _ in rrf([keyword, vector])]
    # 1 and 3 are in both lists so they beat 2 and 4
    assert set(fused[:2]) == {1, 3}
    assert fused[0] == 1  # rank 1 + rank 3 beats rank 3 + rank 1 only on the id tie-break
    assert set(fused) == {1, 2, 3, 4}


def test_rrf_single_list_keeps_order():
    assert [d for d, _ in rrf([[5, 9, 2]])] == [5, 9, 2]


def test_rrf_empty():
    assert rrf([[], []]) == []


def test_where_builds_params_in_order():
    sql, params = _where(Filters(remote=True, location="Bengaluru", level="intern"))
    assert "remote" in sql
    assert sql.count("%s") == len(params) == 2
    assert params == ["%Bengaluru%", "intern"]


def test_resume_keyword_query():
    assert resume_keyword_query(["Python", "C++"]) == '"Python" or "C++"'
    assert resume_keyword_query([]) is None
