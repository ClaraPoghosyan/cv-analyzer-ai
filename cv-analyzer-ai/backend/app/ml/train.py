"""Train (or retrain) the role model and print its evaluation.

    python -m app.ml.train            # train, save, print metrics
    python -m app.ml.train --dry-run  # train and print metrics without saving
"""

import argparse

from app.config import get_settings
from app.ml.catalog import load_role_catalog
from app.ml.role_model import RoleModel


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="Do not save the trained model.")
    args = parser.parse_args()

    catalog = load_role_catalog()
    model = RoleModel.train(catalog)
    info = model.info
    print(f"Status:          {info.status}")
    print(f"Documents:       {info.n_documents} roles in {info.n_families} families")
    print(f"Vocabulary size: {info.vocabulary_size}")
    if info.evaluation:
        ev = info.evaluation
        print(f"Selected k:      {ev.selected_k}")
        print(f"Silhouette:      {ev.silhouette:.3f}  (cosine, -1..1, higher = better separated)")
        print(f"ARI vs families: {ev.adjusted_rand_index:.3f}  (0 = random, 1 = identical grouping)")
        print(f"Purity:          {ev.purity:.3f}")
        print("k   silhouette  inertia")
        for candidate in ev.k_candidates:
            marker = "  <- selected" if candidate.k == ev.selected_k else ""
            print(f"{candidate.k:<3} {candidate.silhouette:>10.3f}  {candidate.inertia:>7.3f}{marker}")
        print("Clusters:")
        for cluster, label in model.cluster_labels.items():
            print(f"  {cluster}: {label:<28} size={ev.cluster_sizes[cluster]:<2} terms={', '.join(model.cluster_terms[cluster])}")
    if not args.dry_run:
        path = model.save(get_settings().ml_model_dir)
        print(f"Saved to {path}")


if __name__ == "__main__":
    main()
