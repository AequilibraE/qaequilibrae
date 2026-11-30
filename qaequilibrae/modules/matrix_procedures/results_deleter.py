def delete_result(project, table_name: str) -> None:
    """Delete a registered result and its table from the results database."""
    if project._results_database_path.is_file() and table_name in project.results:
        project.results.delete_result(table_name)
