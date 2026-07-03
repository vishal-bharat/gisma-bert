import json
import random

import numpy as np
from torch.utils.data import DataLoader
from sentence_transformers import SentenceTransformer, InputExample, losses, evaluation


with open("training_pairs.json", encoding="utf-8") as f:
    all_pairs = json.load(f)

train_raw = [p for p in all_pairs if p["split"] == "train"]
eval_raw  = [p for p in all_pairs if p["split"] == "eval"]

print(f"Training pairs : {len(train_raw)}")
print(f"Eval pairs     : {len(eval_raw)}")

random.shuffle(train_raw)

train_examples = [
    InputExample(texts=[p["text_a"], p["text_b"]], label=float(p["label"]))
    for p in train_raw
]

BATCH_SIZE = 16
train_dataloader = DataLoader(train_examples, shuffle=True, batch_size=BATCH_SIZE)

print("\nLoading base model: all-MiniLM-L6-v2")
model = SentenceTransformer("all-MiniLM-L6-v2")

train_loss = losses.CosineSimilarityLoss(model)

sentences1 = [p["text_a"] for p in eval_raw]
sentences2 = [p["text_b"] for p in eval_raw]
labels     = [float(p["label"]) for p in eval_raw]

evaluator = evaluation.EmbeddingSimilarityEvaluator(
    sentences1, sentences2, labels, name="gisma-eval"
)


def get_spearman(result) -> float:
    if isinstance(result, dict):
        for key in ("spearman_cosine", "spearman_correlation", "spearman"):
            if key in result:
                return float(result[key])
        return float(next(v for v in result.values() if isinstance(v, (int, float))))
    return float(result)


print("\nBaseline (before fine-tuning):")
baseline_score = get_spearman(evaluator(model, output_path=None))
print(f"  Spearman: {baseline_score:.4f}")

EPOCHS       = 4
WARMUP_RATE  = 0.1
total_steps  = len(train_dataloader) * EPOCHS
warmup_steps = int(total_steps * WARMUP_RATE)

print(f"\nFine-tuning GISMABERT")
print(f"  Epochs      : {EPOCHS}")
print(f"  Batch size  : {BATCH_SIZE}")
print(f"  Total steps : {total_steps}")
print(f"  Warmup steps: {warmup_steps}")
print(f"  Output      : ./gismabert/\n")

model.fit(
    train_objectives=[(train_dataloader, train_loss)],
    evaluator=evaluator,
    epochs=EPOCHS,
    warmup_steps=warmup_steps,
    evaluation_steps=max(100, len(train_dataloader) // 2),
    output_path="./gismabert",
    save_best_model=True,
    show_progress_bar=True,
    checkpoint_save_steps=0,
)

print("\nAfter fine-tuning:")
final_model = SentenceTransformer("./gismabert")
final_score = get_spearman(evaluator(final_model, output_path=None))
print(f"  Spearman: {final_score:.4f}  (improvement: +{final_score - baseline_score:.4f})")

print("\nSanity check -- cosine similarity scores:")

test_cases = [
    (
        "Python SQL Machine Learning Data Analysis Pandas",
        "Junior Data Analyst -- Python and SQL required, ML experience a plus",
        "should be HIGH  (Data Science match)",
    ),
    (
        "Python SQL Machine Learning Data Analysis Pandas",
        "HR Manager -- recruitment, payroll, employee relations",
        "should be LOW   (HR, not Data Science)",
    ),
    (
        "Marketing SEO Google Analytics Content Marketing",
        "Digital Marketing Manager -- SEO, Google Ads, social media campaigns",
        "should be HIGH  (Marketing match)",
    ),
    (
        "Marketing SEO Google Analytics Content Marketing",
        "Backend Developer -- Python, Django, REST APIs, Docker",
        "should be LOW   (Dev, not Marketing)",
    ),
]

for text_a, text_b, note in test_cases:
    emb_a = final_model.encode(text_a)
    emb_b = final_model.encode(text_b)
    score = float(np.dot(emb_a, emb_b) / (np.linalg.norm(emb_a) * np.linalg.norm(emb_b)))
    print(f"  {note}")
    print(f"    score: {score:.3f}\n")

print("Training complete. Model saved to ./gismabert/")
