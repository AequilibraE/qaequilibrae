from copy import deepcopy

import yaml

from qaequilibrae.modules.common_tools.parameters_dialog import ParameterDialog


def test_load_parameters_dialog(ae_with_project, qtbot):
    dialog = ParameterDialog(ae_with_project)

    assert dialog.but_close.text() == "Cancel and close"

    dialog.text_box.setText("assignment: {equilibrium: {rgap: true}}")
    dialog.validate_data()

    messagebar = ae_with_project.iface.messageBar()
    assert messagebar.messages[2][0] == "Error:Parameter structure was compromised. Please reset to default.", (
        "Level 2 error message is missing"
    )

    dialog.load_default_data()

    parameters = deepcopy(dialog.default_values)
    parameters["assignment"]["equilibrium"].update(maximum_iterations=123, rgap=0.03)
    dialog.text_box.setText(yaml.safe_dump(parameters))
    dialog.save_new_parameters()

    assert dialog.current_data["assignment"]["equilibrium"]["maximum_iterations"] == 123
    assert dialog.current_data["assignment"]["equilibrium"]["rgap"] == 0.03
    assert dialog.but_close.text() == "Close"
    assert ae_with_project.project.parameters["assignment"]["equilibrium"] == parameters["assignment"]["equilibrium"]

    dialog.exit_procedure()
