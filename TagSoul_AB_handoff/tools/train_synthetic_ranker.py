"""Deterministic engineering trial using catalog metadata and synthetic labels."""
import argparse
import csv
import itertools
import json
import math
import random
import statistics
from pathlib import Path

from tagsoul_advisor.config import Settings
from tagsoul_advisor.embeddings import FACETS, OllamaEncoder, catalog_texts, text_hash, write_json
from tagsoul_advisor.models import Profile
from tagsoul_advisor.ranking import FEATURE_NAMES, RuleRanker, build_ranker, features
from tagsoul_catalog import Catalog, eligible_products

# Keep room/outfit and the targeted aesthetic facet represented across splits.
SYNTHETIC_WEIGHTS = dict(zip(FACETS, (2, 3, 2, 5, 4), strict=True))


def synthetic_score(row):
    matches = row["matched_features"]
    return sum(weight for facet, weight in SYNTHETIC_WEIGHTS.items() if matches.get(facet))


def build_pairs(catalog, randomizer):
    items = catalog.products()
    tasks = []
    for scene in ("room", "outfit"):
        scene_items = [row for row in items if scene in row["scenes"]]
        for facet in FACETS:
            values = sorted({value for row in scene_items for value in row[facet]})
            randomizer.shuffle(values)
            count = 0
            for value in values:
                counterpart = FACETS[(FACETS.index(facet) + 2) % len(FACETS)]
                alternatives = sorted({tag for item in scene_items for tag in item[counterpart]})
                preferences = {facet: [value]}
                if alternatives:
                    preferences[counterpart] = [randomizer.choice(alternatives)]
                profile = Profile(scene=scene, budget_max_fen=40000, **preferences)
                candidates = eligible_products(profile, scene_items)
                if len(candidates) < 2:
                    continue
                rows = RuleRanker().rank(profile, candidates).rows
                pairs = list(itertools.combinations(rows, 2))
                distinct = [pair for pair in pairs if synthetic_score(pair[0]) != synthetic_score(pair[1])]
                ties = [pair for pair in pairs if synthetic_score(pair[0]) == synthetic_score(pair[1])]
                if not distinct:
                    continue
                tradeoffs = [(left, right) for left, right in distinct
                             if (left["score"] - right["score"]) *
                                (synthetic_score(left) - synthetic_score(right)) <= 0]
                sample = randomizer.sample(tradeoffs, min(2, len(tradeoffs)))
                remaining = [pair for pair in distinct if pair not in sample]
                sample += randomizer.sample(remaining, min(3 - len(sample), len(remaining)))
                sample += randomizer.sample(ties, min(1, len(ties)))
                count += 1
                tasks.append((profile, candidates, sample, "test" if count == 1 else "train"))
                if count == 5:
                    break
    return tasks


def fit_logreg(differences):
    """Fit L2-regularized logistic regression on mirrored feature differences."""
    mirrored = [(row, y) for row, y in differences]
    mirrored += [([-x for x in row], 1 - y) for row, y in differences]
    scales = [statistics.pstdev(column) or 1.0 for column in zip(*(row for row, _ in mirrored), strict=True)]
    points = [([x / scale for x, scale in zip(row, scales, strict=True)], y) for row, y in mirrored]
    weights = [0.0] * len(scales)
    for _ in range(600):
        gradient = [0.05 * weight for weight in weights]
        for row, y in points:
            margin = sum(x * weight for x, weight in zip(row, weights, strict=True))
            prediction = 1 / (1 + math.exp(-max(-40, min(40, margin))))
            for index, value in enumerate(row):
                gradient[index] += (prediction - y) * value / len(points)
        weights = [weight - 0.1 * delta for weight, delta in zip(weights, gradient, strict=True)]
    return scales, [weight / scale for weight, scale in zip(weights, scales, strict=True)]


def accuracy(comparisons):
    if not comparisons:
        return None
    return sum(0.5 if left == right else float((left > right) == bool(y))
               for left, right, y in comparisons) / len(comparisons)


def main():
    settings = Settings.from_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("evaluation/artifacts"))
    parser.add_argument("--catalog", type=Path, default=settings.catalog_db)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--with-bge", action="store_true")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    catalog = Catalog(args.catalog)
    version = catalog.version()
    tasks = build_pairs(catalog, rng)
    labels, training, testing = [], [], []
    for index, (profile, candidates, pairs, split) in enumerate(tasks, 1):
        for left, right in pairs:
            if rng.getrandbits(1):
                left, right = right, left
            delta = synthetic_score(left) - synthetic_score(right)
            labels.append({
                "task_id": f"synthetic-{index:03}", "participant_alias": "",
                "profile_json": profile.model_dump_json(), "left_product_id": left["product_id"],
                "right_product_id": right["product_id"], "choice": "left" if delta > 0 else "right" if delta < 0 else "tie",
                "annotation_source": "rule_synthetic", "catalog_version": version, "split": split,
            })
            if not delta:
                continue
            y = int(delta > 0)
            if split == "train":
                training.append(([a - b for a, b in zip(features(left), features(right), strict=True)], y))
            else:
                testing.append((index, profile, candidates, left, right, y))
    if not training or not testing:
        raise SystemExit("Catalog has insufficient synthetic comparisons in either split.")
    scales, weights = fit_logreg(training)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "pairwise_labels_rule_synthetic.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(labels[0]))
        writer.writeheader()
        writer.writerows(labels)
    artifact = args.output / "ranker_logreg_synthetic.json"
    write_json(artifact, {"catalog_version": version, "annotation_source": "rule_synthetic",
                          "seed": args.seed, "teacher_weights": SYNTHETIC_WEIGHTS, "feature_names": FEATURE_NAMES,
                          "scales": scales, "weights": weights, "intercept": 0.0})
    learned = build_ranker("learned_synthetic", None, catalog_version=version, learned_model=artifact)
    hybrid = None
    if args.with_bge:
        hybrid = build_ranker("bge", settings.bge_index, catalog_version=version,
                              encoder=OllamaEncoder(settings.ollama_url, settings.bge_model),
                              texts={key: text_hash(value) for key, value in catalog_texts(catalog).items()})
    comparisons = {"rules": [], "learned": [], "bge": []}
    model_rankings, bge_rankings, failures = {}, {}, []
    for task, profile, candidates, left, right, y in testing:
        left_id, right_id = left["product_id"], right["product_id"]
        comparisons["rules"].append((left["score"], right["score"], y))
        if task not in model_rankings:
            result = learned.rank(profile, candidates)
            if result.fallback_reason:
                raise SystemExit(result.fallback_reason)
            model_rankings[task] = {row["product_id"]: row["score"] for row in result.rows}
        scores = model_rankings[task]
        comparisons["learned"].append((scores[left_id], scores[right_id], y))
        if hybrid is not None:
            if task not in bge_rankings:
                result = hybrid.rank(profile, candidates)
                bge_rankings[task] = (None if result.fallback_reason else
                                      {row["product_id"]: row["score"] for row in result.rows})
                if result.fallback_reason:
                    failures.append({"task": task, "reason": result.fallback_reason})
            scores = bge_rankings[task]
            if scores is not None:
                comparisons["bge"].append((scores[left_id], scores[right_id], y))
    summary = {
        "annotation_source": "rule_synthetic", "catalog_version": version, "seed": args.seed,
        "tasks": len(tasks), "pairs": len(labels), "train_non_ties": len(training),
        "test_non_ties": len(testing), "held_out_tasks": len(model_rankings),
        "ties": sum(row["choice"] == "tie" for row in labels),
        "accuracy": {key: accuracy(values) for key, values in comparisons.items()},
        "compared_pairs": {key: len(values) for key, values in comparisons.items()},
        "bge_failures": failures,
    }
    write_json(args.output / "ranker_synthetic_report.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
