import pandas as pd


def list_results(project) -> pd.DataFrame:
    results = project.results.list()
    return results.assign(
        WARNINGS=[
            "" if project.results.table_exists(name) else "Table not found in the results database"
            for name in results["table_name"]
        ]
    )
