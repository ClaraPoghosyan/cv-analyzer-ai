"""TF-IDF + cosine similarity between a CV and a job description, with exact explanations.

Why the explanation is exact: both TF-IDF vectors are L2-normalised, so

    cosine(cv, job) = sum over terms t of cv[t] * job[t]

Each term's product cv[t] * job[t] is therefore its precise contribution to the score;
the listed contributions add up to the similarity value.

The IDF statistics are fitted on the reference role catalog plus the two documents, so
words common to all IT job texts get a low weight and distinctive terms a high one.
"""

import numpy as np

from app.ml.preprocessing import build_vectorizer
from app.models.ml import TermContribution, TermWeight, TextSimilarity


def compute_text_similarity(
    cv_text: str,
    job_text: str,
    reference_documents: list[str],
    top_n: int = 10,
) -> TextSimilarity:
    vectorizer = build_vectorizer()
    matrix = vectorizer.fit_transform([*reference_documents, cv_text, job_text]).tocsr()
    terms = vectorizer.get_feature_names_out()

    cv_vec = matrix[len(reference_documents)]
    job_vec = matrix[len(reference_documents) + 1]
    cv_dense = cv_vec.toarray().ravel()
    job_dense = job_vec.toarray().ravel()

    products = cv_dense * job_dense
    cosine = float(np.clip(products.sum(), 0.0, 1.0))

    shared_idx = np.argsort(-products)[:top_n]
    top_shared = [
        TermContribution(
            term=str(terms[i]),
            contribution=round(float(products[i]), 4),
            cv_weight=round(float(cv_dense[i]), 4),
            jd_weight=round(float(job_dense[i]), 4),
        )
        for i in shared_idx
        if products[i] > 0
    ]

    missing_mask = (job_dense > 0) & (cv_dense == 0)
    vocabulary = vectorizer.vocabulary_

    def truly_missing(i: int) -> bool:
        # A bigram such as "python backend" is not a real gap if the CV contains every word of it.
        words = str(terms[i]).split()
        return len(words) == 1 or not all(w in vocabulary and cv_dense[vocabulary[w]] > 0 for w in words)

    missing_idx = [i for i in np.argsort(-job_dense) if missing_mask[i] and truly_missing(i)][:top_n]
    missing = [TermWeight(term=str(terms[i]), weight=round(float(job_dense[i]), 4)) for i in missing_idx]

    if reference_documents:
        reference_matrix = matrix[: len(reference_documents)]
        reference_sims = (reference_matrix @ cv_vec.T).toarray().ravel()
        percentile = float((reference_sims < cosine).mean() * 100)
    else:
        percentile = 0.0

    return TextSimilarity(
        cosine_similarity=round(cosine, 4),
        percentile_vs_reference_roles=round(percentile, 1),
        top_shared_terms=top_shared,
        missing_job_terms=missing,
        vocabulary_size=len(terms),
        corpus_documents=matrix.shape[0],
    )
