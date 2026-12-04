import pandas as pd


def list_results(project) -> pd.DataFrame:
    """List saved results and flag metadata with a missing output table."""
    results = project.results.list().reset_index(drop=True)
    if "table_name" not in results:
        results["table_name"] = pd.Series(dtype=str)
    names = results["table_name"]
    with project.results_connection as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return results.assign(
        WARNINGS=names.map(lambda name: "" if name in tables else "Table not found in the results database")
    )
