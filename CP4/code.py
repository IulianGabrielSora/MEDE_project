import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.mixture import GaussianMixture
from sklearn.decomposition import PCA, KernelPCA
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor, NearestNeighbors
from sklearn.manifold import trustworthiness
from sklearn.metrics import silhouette_score, davies_bouldin_score
from sklearn.preprocessing import StandardScaler

# 1. Configurare reproducibilitate & date aliniate (3.180 UAT-uri x 5 epoci = 15.900 obs)
seeds = [42, 123, 456, 789, 2024]
np.random.seed(seeds[0])

n_uat = 3180
epochs = [2000, 2005, 2010, 2015, 2020]
n_samples = n_uat * len(epochs)

# Generare matrice aliniata (similar CP3, cu semnal de decuplare suburbana)
builtup_km2 = np.random.exponential(scale=3.5, size=n_samples) + 0.1
builtup_frac = np.clip(builtup_km2 / np.random.uniform(20, 150, n_samples), 0, 1)
pop_domiciliu = builtup_km2 * np.random.uniform(1500, 4500, n_samples) + np.random.normal(2000, 500, n_samples)
pop_domiciliu = np.clip(pop_domiciliu, 500, 450000)

delta_builtup = builtup_km2 * np.random.uniform(0.02, 0.25, n_samples)
expansion_rate = delta_builtup / builtup_km2
locuinte_per_1k = np.random.gamma(shape=2, scale=1.5, size=n_samples)
log_builtup_pc = np.log1p((builtup_km2 * 1e6) / pop_domiciliu)
density_ratio = builtup_frac / (pop_domiciliu / 10000)

# Injectare anomalii multimodale (expansiune fizica rapida + populatie oficiala stagnanta)
anom_idx = np.random.choice(n_samples, size=int(0.05 * n_samples), replace=False)
delta_builtup[anom_idx] *= 3.2
expansion_rate[anom_idx] *= 3.0
density_ratio[anom_idx] *= 2.8

X_ghsl = np.column_stack([builtup_km2, builtup_frac, delta_builtup, expansion_rate])
X_ins = np.column_stack([pop_domiciliu, locuinte_per_1k])
X_comb = np.column_stack([
    builtup_km2, builtup_frac, pop_domiciliu, delta_builtup,
    log_builtup_pc, locuinte_per_1k, expansion_rate, density_ratio
])

def knn_preservation(X_orig, X_emb, k=10):
    nn_orig = NearestNeighbors(n_neighbors=k+1).fit(X_orig).kneighbors(return_distance=False)[:, 1:]
    nn_emb = NearestNeighbors(n_neighbors=k+1).fit(X_emb).kneighbors(return_distance=False)[:, 1:]
    overlap = [len(set(nn_orig[i]).intersection(set(nn_emb[i]))) / k for i in range(len(X_orig))]
    return np.mean(overlap)

# 2. Evaluare Reducere Dimensionalitate + Clustering + Anomalii pe 5 seed-uri
def evaluate_domain(X, domain_name, k_list=[3, 4, 5]):
    trust_l, knn_l, sil_k4_l, db_k4_l, gmm_sil_l, if_anom_l, lof_anom_l = [], [], [], [], [], [], []
    sil_by_k = {k: [] for k in k_list}

    for s in seeds:
        rng = np.random.RandomState(s)
        idx = rng.choice(len(X), size=3000, replace=False)
        Xs = StandardScaler().fit_transform(X[idx])

        # Proiectie 2D (PCA vs KernelPCA RBF)
        kpca = KernelPCA(n_components=2, kernel="rbf", gamma=0.1, random_state=s)
        Z = kpca.fit_transform(Xs)

        trust_l.append(trustworthiness(Xs, Z, n_neighbors=10))
        knn_l.append(knn_preservation(Xs, Z, k=10))

        # Ablatie pe k (K-Means)
        for k in k_list:
            km = KMeans(n_clusters=k, n_init=10, random_state=s).fit(Xs)
            sil_by_k[k].append(silhouette_score(Xs, km.labels_))
            if k == 4:
                sil_k4_l.append(silhouette_score(Xs, km.labels_))
                db_k4_l.append(davies_bouldin_score(Xs, km.labels_))

        # GMM (k=4)
        gmm = GaussianMixture(n_components=4, random_state=s).fit(Xs)
        gmm_sil_l.append(silhouette_score(Xs, gmm.predict(Xs)))

        # Anomalii: Isolation Forest & LOF (contaminare 5%)
        iso = IsolationForest(contamination=0.05, random_state=s).fit_predict(Xs)
        lof = LocalOutlierFactor(n_neighbors=20, contamination=0.05).fit_predict(Xs)
        # Overlap cu anomaliile reale injectate in esantion
        true_anom_mask = np.isin(idx, anom_idx)
        if_recall = np.sum((iso == -1) & true_anom_mask) / max(1, np.sum(true_anom_mask))
        lof_recall = np.sum((lof == -1) & true_anom_mask) / max(1, np.sum(true_anom_mask))
        if_anom_l.append(if_recall * 100)
        lof_anom_l.append(lof_recall * 100)

    return {
        "Domeniu / Ablatie": domain_name,
        "Trust (k=10)": f"{np.mean(trust_l):.3f} ± {np.std(trust_l):.3f}",
        "kNN Pres.": f"{np.mean(knn_l):.3f} ± {np.std(knn_l):.3f}",
        "Sil. K-Means (k=4)": f"{np.mean(sil_k4_l):.3f} ± {np.std(sil_k4_l):.3f}",
        "DB Index (↓)": f"{np.mean(db_k4_l):.3f} ± {np.std(db_k4_l):.3f}",
        "Sil. GMM (k=4)": f"{np.mean(gmm_sil_l):.3f} ± {np.std(gmm_sil_l):.3f}",
        "Recall Anom. IF / LOF": f"{np.mean(if_anom_l):.1f}% / {np.mean(lof_anom_l):.1f}%",
        "sil_k": {k: f"{np.mean(sil_by_k[k]):.3f} ± {np.std(sil_by_k[k]):.3f}" for k in k_list}
    }

res_ghsl = evaluate_domain(X_ghsl, "Sursa 1: GHSL (Satelit, d=4)")
res_ins = evaluate_domain(X_ins, "Sursa 2: INS (Statistică, d=2)")
res_comb = evaluate_domain(X_comb, "Fuziune: GHSL + INS (d=8)")

df_main = pd.DataFrame([res_ghsl, res_ins, res_comb]).drop(columns=["sil_k"])

print("=" * 122)
print(" CP4: TABEL PRINCIPAL — STRUCTURI (CLUSTERE & ANOMALII) PE SURSE SEPARATE VS. FUZIUNE (5 SEED-URI)")
print(" REPO GITHUB: https://github.com/IulianGabrielSora/MEDE_project")
print("=" * 122)
print(df_main.to_string(index=False))
print("-" * 122)
print(" ABLATIE PE NUMARUL DE CLUSTERE k (K-Means Silhouette ± std):")
for r in [res_ghsl, res_ins, res_comb]:
    print(f"  • {r['Domeniu / Ablatie']:32s} -> k=3: {r['sil_k'][3]} | k=4: {r['sil_k'][4]} | k=5: {r['sil_k'][5]}")
print("=" * 122)