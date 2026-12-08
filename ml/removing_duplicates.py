import os
import torch
import faiss
import shutil
import numpy as np
from PIL import Image
from tqdm import tqdm
import open_clip

# ----------------------------
# Paths
# ----------------------------
input_folder = "/home/kavin/Projects/TRAFFIC-SENSE/data/dataset_unique1"
output_folder = "/home/kavin/Projects/TRAFFIC-SENSE/data/dataset_unique2"

os.makedirs(output_folder, exist_ok=True)

similarity_threshold = 0.80

# ----------------------------
# Load CLIP model
# ----------------------------
device = "cuda" if torch.cuda.is_available() else "cpu"

model, _, preprocess = open_clip.create_model_and_transforms(
    "ViT-B-32",
    pretrained="laion2b_s34b_b79k"
)

model = model.to(device)
model.eval()

# ----------------------------
# Load image paths
# ----------------------------
image_paths = [
    os.path.join(input_folder, f)
    for f in os.listdir(input_folder)
    if f.lower().endswith((".jpg", ".jpeg", ".png"))
]

print("Total images:", len(image_paths))

# ----------------------------
# Compute embeddings
# ----------------------------
embeddings = []

for path in tqdm(image_paths, desc="Extracting CLIP embeddings"):

    image = preprocess(Image.open(path)).unsqueeze(0).to(device)

    with torch.no_grad():
        emb = model.encode_image(image)

    emb = emb.cpu().numpy()
    emb = emb / np.linalg.norm(emb)

    embeddings.append(emb[0])

embeddings = np.array(embeddings).astype("float32")

# ----------------------------
# Build FAISS index
# ----------------------------
index = faiss.IndexFlatIP(embeddings.shape[1])
index.add(embeddings)

# ----------------------------
# Find duplicates
# ----------------------------
duplicates = set()
unique_indices = []

for i in tqdm(range(len(embeddings)), desc="Clustering similar images"):

    if i in duplicates:
        continue

    unique_indices.append(i)

    D, I = index.search(embeddings[i:i+1], k=20)

    for j, sim in zip(I[0], D[0]):

        if i == j:
            continue

        if sim > similarity_threshold:
            duplicates.add(j)

# ----------------------------
# Copy unique images
# ----------------------------
for idx in unique_indices:

    src = image_paths[idx]
    dst = os.path.join(output_folder, os.path.basename(src))

    shutil.copy(src, dst)

print("\nOriginal images:", len(image_paths))
print("Unique images kept:", len(unique_indices))
print("Duplicates removed:", len(duplicates))
print("Saved to:", output_folder)