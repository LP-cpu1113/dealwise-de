from phase2.rent_model.region_clustering import cluster_regions


def test_cluster_regions_covers_every_location_once():
    result = cluster_regions()
    assert result.k >= 2
    assert sum(c.n_locations for c in result.clusters) == len(result.locations)


def test_cluster_regions_silhouette_is_a_valid_score():
    result = cluster_regions()
    assert -1.0 <= result.silhouette <= 1.0


def test_clusters_sorted_by_descending_price():
    result = cluster_regions()
    prices = [c.avg_price_per_sqm for c in result.clusters]
    assert prices == sorted(prices, reverse=True)
