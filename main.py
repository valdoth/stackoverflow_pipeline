import os
import pathlib
from typing import Dict, List

from dotenv import load_dotenv
import pandas as pd
import requests


DATA_PATH = pathlib.Path("data") / "survey_results_public.csv"
SUPABASE_TABLE = "most_popular_technologies"


# Charger automatiquement les variables définies dans le fichier .env (s'il existe)
load_dotenv()


SEGMENT_NAMES = [
    "All Respondents",
    "Professional Developers",
    "Learning to Code",
    "Professionals that Use AI",
    "Learners that Use AI",
]


def _explode_multiselect_column(df: pd.DataFrame, column: str) -> pd.Series:
    """Retourne un Series (index = technologie, valeur = nombre de répondants).

    Les colonnes multi-sélection sont séparées par un point-virgule dans le CSV.
    """

    if column not in df.columns:
        return pd.Series(dtype="int64")

    non_null = df[column].dropna()
    if non_null.empty:
        return pd.Series(dtype="int64")

    exploded = non_null.str.split(";").explode().str.strip()
    return exploded.value_counts().sort_values(ascending=False)


def _segment_mask(df: pd.DataFrame, segment: str) -> pd.Series:
    """Construit un masque booléen pour le segment donné.

    Les règles sont inspirées de la documentation du sondage, mais restent approximatives.
    """

    main_branch = df.get("MainBranch")
    ai_select = df.get("AISelect")

    # Par défaut: tout le monde
    if segment == "All Respondents" or main_branch is None:
        return pd.Series(True, index=df.index)

    mb = main_branch.fillna("").str.lower()
    ai = ai_select.fillna("") if ai_select is not None else pd.Series("", index=df.index)

    is_professional = mb.str.contains("developer by profession", case=False, na=False)
    is_learning = mb.str.contains("student", case=False, na=False) | mb.str.contains(
        "learning to code", case=False, na=False
    )

    # On considère qu'un répondant "utilise l'IA" si la réponse n'est pas une variante de
    # "I don't use AI or AI-enabled tools".
    no_ai_patterns = ["don't use ai", "do not use ai", "i don't use ai"]
    uses_ai = ai.astype(str).str.lower().pipe(
        lambda s: ~s.apply(lambda v: any(p in v for p in no_ai_patterns))
    )

    if segment == "Professional Developers":
        return is_professional
    if segment == "Learning to Code":
        return is_learning
    if segment == "Professionals that Use AI":
        return is_professional & uses_ai
    if segment == "Learners that Use AI":
        return is_learning & uses_ai

    # Segment inconnu -> tout le monde
    return pd.Series(True, index=df.index)


def _compute_segment_percentages(
    df: pd.DataFrame,
    column: str,
    category: str,
    segment_labels: List[str],
) -> pd.DataFrame:
    """Calcule le pourcentage d'utilisation par technologie et segment.

    Retourne un DataFrame avec colonnes: technology, segment, percentage, category.
    """

    records: List[Dict[str, object]] = []

    for segment in segment_labels:
        mask = _segment_mask(df, segment)
        df_segment = df[mask]

        if df_segment.empty:
            continue

        counts = _explode_multiselect_column(df_segment, column)
        if counts.empty:
            continue

        total_segment = len(df_segment)
        percentages = counts / total_segment

        for tech, pct in percentages.items():
            records.append(
                {
                    "technology": tech,
                    "segment": segment,
                    "percentage": float(pct),
                    "category": category,
                }
            )

    return pd.DataFrame.from_records(records, columns=["technology", "segment", "percentage", "category"])


def _get_supabase_conf() -> Dict[str, str]:
    """Lit la configuration Supabase dans les variables d'environnement.

    Variables attendues :
      - SUPABASE_URL : URL de ton projet Supabase, ex: https://xyzcompany.supabase.co
      - SUPABASE_SERVICE_KEY : clé de service (ou anon key pour des tests)
    """

    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")

    if not url or not key:
        return {}

    return {"url": url.rstrip("/"), "key": key}


def _push_to_supabase(df: pd.DataFrame, chart_name: str, year: int = 2025) -> None:
    """Envoie les lignes du DataFrame vers Supabase via l'API REST.

    Le DataFrame doit contenir les colonnes: technology, segment, percentage, category.
    """

    conf = _get_supabase_conf()
    if not conf:
        print("  [Supabase] Configuration manquante (SUPABASE_URL / SUPABASE_SERVICE_KEY), envoi ignoré.")
        return

    if df.empty:
        print("  [Supabase] Aucun enregistrement à envoyer.")
        return

    records = []
    for row in df.itertuples(index=False):
        records.append(
            {
                "year": year,
                "chart_name": chart_name,
                "technology": getattr(row, "technology"),
                "segment": getattr(row, "segment"),
                "percentage": float(getattr(row, "percentage")),
                "category": getattr(row, "category"),
            }
        )

    url = f"{conf['url']}/rest/v1/{SUPABASE_TABLE}"
    headers = {
        "apikey": conf["key"],
        "Authorization": f"Bearer {conf['key']}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }

    # Envoi par paquets pour éviter de trop gros payloads
    batch_size = 500
    total = len(records)
    for start in range(0, total, batch_size):
        batch = records[start : start + batch_size]
        resp = requests.post(url, json=batch, headers=headers, timeout=30)
        try:
            resp.raise_for_status()
        except requests.HTTPError as exc:  # pragma: no cover - log de debug
            print(f"  [Supabase] Erreur lors de l'envoi ({start}-{start+len(batch)}): {exc} - {resp.text}")
            return

    print(f"  [Supabase] {total} lignes envoyées dans {SUPABASE_TABLE} pour {chart_name}.")


def main() -> None:
    extract()
    transform()
    load()


def extract() -> None:
    """Étape d'extraction.

    Ici on se contente de vérifier la présence du fichier source et de logguer
    quelques informations. La lecture effective du CSV est réalisée dans
    l'étape de transformation.
    """

    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Fichier de données introuvable: {DATA_PATH}")

    print(f"Source disponible: {DATA_PATH}")


def transform() -> None:
    """Étape de transformation.

    Charge le CSV brut, calcule les pourcentages par technologie et par segment
    pour chaque famille (languages, databases, cloud, webframeworks, IDEs, LLMs)
    et écrit les résultats dans des fichiers CSV dans le dossier outputs/.
    Aucune écriture vers Supabase n'est effectuée ici.
    """

    print(f"Chargement des données depuis {DATA_PATH}…")
    df = pd.read_csv(DATA_PATH)
    print(f"{len(df):,} réponses chargées.")

    output_dir = pathlib.Path("outputs")
    output_dir.mkdir(exist_ok=True)

    # Mapping des graphiques de la section 2.1 vers les colonnes du CSV
    # filename = nom du fichier CSV
    # chart_name = identifiant logique du graphe
    charts = {
        "most_popular_languages": {
            "column": "LanguageHaveWorkedWith",
            "category": "language",
            "chart_name": "languages",
        },
        "most_popular_databases": {
            "column": "DatabaseHaveWorkedWith",
            "category": "database",
            "chart_name": "databases",
        },
        "most_popular_cloud": {
            "column": "PlatformHaveWorkedWith",
            "category": "cloud",
            "chart_name": "cloud",
        },
        "most_popular_webframeworks": {
            "column": "WebframeHaveWorkedWith",
            "category": "webframework",
            "chart_name": "webframeworks",
        },
        "most_popular_devenvs": {
            "column": "DevEnvsHaveWorkedWith",
            "category": "ide",
            "chart_name": "devenvs",
        },
        "most_popular_llms": {
            # Le nom exact de la colonne peut varier légèrement (ex: AIModelsHaveWorkedWith).
            # On cherche dynamiquement la première colonne qui commence par "AIModelsHave".
            "column": None,
            "category": "llm",
            "chart_name": "llms",
        },
    }

    # Résolution dynamique de la colonne LLM si nécessaire
    if charts["most_popular_llms"]["column"] is None:
        llm_cols = [c for c in df.columns if c.startswith("AIModelsHave")]
        if llm_cols:
            charts["most_popular_llms"]["column"] = llm_cols[0]
        else:
            print("Avertissement: aucune colonne AIModelsHave* trouvée, le graphe LLM sera ignoré.")

    for filename, info in charts.items():
        column = info["column"]
        category = info["category"]
        chart_name = info.get("chart_name", filename)

        if column is None or column not in df.columns:
            print(f"\n[IGNORÉ] {filename}: colonne {column!r} introuvable dans le CSV.")
            continue

        print(f"\n=== Calcul du graphe {chart_name} ({category}) ===")
        result = _compute_segment_percentages(
            df=df,
            column=column,
            category=category,
            segment_labels=SEGMENT_NAMES,
        )

        if result.empty:
            print("  Aucun enregistrement calculé, rien à écrire.")
            continue

        csv_path = output_dir / f"{filename}.csv"
        result.to_csv(csv_path, index=False)
        print(f"  -> {csv_path} ({len(result)} lignes).")

    print("\nÉtape de transformation terminée. Les fichiers CSV sont dans le dossier 'outputs/'.")


def load() -> None:
    """Étape de chargement.

    Lit les CSV générés par transform() et pousse les données vers Supabase.
    """

    output_dir = pathlib.Path("outputs")
    if not output_dir.exists():
        print("Dossier 'outputs/' introuvable, rien à charger.")
        return

    files = {
        "most_popular_languages.csv": "languages",
        "most_popular_databases.csv": "databases",
        "most_popular_cloud.csv": "cloud",
        "most_popular_webframeworks.csv": "webframeworks",
        "most_popular_devenvs.csv": "devenvs",
        "most_popular_llms.csv": "llms",
    }

    for filename, chart_name in files.items():
        csv_path = output_dir / filename
        if not csv_path.exists():
            print(f"[LOAD] Fichier {csv_path} introuvable, ignoré.")
            continue

        print(f"[LOAD] Chargement de {csv_path} pour chart_name={chart_name}…")
        df = pd.read_csv(csv_path)
        _push_to_supabase(df, chart_name=chart_name, year=2025)

    print("\nÉtape de chargement terminée vers Supabase.")


if __name__ == "__main__":
    main()
