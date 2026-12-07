def delete_result(project, table_name: str) -> None:
    """Remove the table and its metadata from the results database."""
    project.results.delete_result(table_name)
