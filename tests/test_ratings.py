from hce.rate import nearest_anchor
from hce.ratings import anchor_rating, anchor_table


def test_scale_is_pinned_and_rising():
    labels, ratings = anchor_table()
    assert anchor_rating(2900) == 2900
    assert ratings == sorted(ratings)
    assert min(ratings) < anchor_rating(2850) < 2900


def test_nearest_anchor_uses_measured_ratings():
    for label, rating in zip(*anchor_table()):
        assert nearest_anchor(rating) == label
