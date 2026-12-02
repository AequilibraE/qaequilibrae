from os.path import dirname, join

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QTableWidgetItem

from qaequilibrae.modules.common_tools import (
    BaseDialog,
    LiveLogBridge,
    connect_progress_widgets,
    project_has_transit,
)
from qaequilibrae.modules.processing_provider.transit_procedures.gtfs_import_runner import import_gtfs_feeds
from qaequilibrae.modules.transit_procedures import GTFSFeed


class GTFSImporter(BaseDialog):
    def __init__(self, qgis_project):
        super().__init__(
            ui_file=join(dirname(__file__), "forms/gtfs_importer.ui"),
            qgis_project=qgis_project,
        )

    def _base_ui_setup(self):
        self.progress_box.setVisible(False)
        self.progress_box.setEnabled(False)
        self.but_add.clicked.connect(self.add_gtfs_feed)
        self.but_execute.clicked.connect(self.execute_importer)
        self.list_feeds.setColumnWidth(0, 230)
        self.feeds = []
        self.done = 1
        self.progress_bridge = LiveLogBridge()
        connect_progress_widgets(self.progress_bridge, self.progressbar, self.progress_label)

        self.is_pt_database = project_has_transit(self.qgis_project.project)

        if self.is_pt_database:
            self.rdo_clear.setText(self.tr("Overwrite Routes"))
            self.rdo_keep.setText(self.tr("Add to Existing Routes"))
        else:
            self.label_3.setText(self.tr("Add transit table"))
            self.rdo_clear.setText(self.tr("Create new route system"))
            self.rdo_keep.setVisible(False)
            self.rdo_clear.setChecked(True)
        self.setFixedHeight(380)
        self.items = [self.config_box, self.progress_box]

    def add_gtfs_feed(self):
        self.dlg2 = GTFSFeed(self.qgis_project)
        if not self.dlg2.open_feed():
            self.dlg2.reject()
            return
        self.dlg2.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint)
        self.dlg2.show()
        self.dlg2.exec()
        if self.dlg2.feed is not None:
            self.set_feed(self.dlg2.feed)

    def set_feed(self, feed):
        if feed is None:
            return

        self.feeds.append(feed)
        self.list_feeds.setRowCount(self.list_feeds.rowCount() + 1)
        feed_txt = QTableWidgetItem(f"{feed.agency} ({feed.date})")
        feed_txt.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        self.list_feeds.setItem(self.list_feeds.rowCount() - 1, 0, feed_txt)

    def execute_importer(self):
        if not self.feeds:
            self.qgis_project.iface_error_message(self.tr("Add a feed before starting the import."))
            return
        for item in self.items:
            item.setVisible(not item.isVisible())
            item.setEnabled(not item.isEnabled())
        self.setFixedHeight(176)

        project = self.qgis_project.project
        try:
            transit = project.transit if project_has_transit(project) else project.scenario.create_transit_database()
            feeds = [selection.builder(transit) for selection in self.feeds]
            for feed in feeds:
                if self.check_allow_map_match.isChecked():
                    feed.set_allow_map_match()
            import_gtfs_feeds(
                project,
                feeds,
                overwrite=self.rdo_clear.isChecked() and self.is_pt_database,
                signal_handler=self.signal_handler,
            )
        except Exception as error:
            self.qgis_project.iface_error_message(str(error), self.tr("GTFS import failed"))
            self.progress_box.hide()
            self.progress_box.setEnabled(False)
            self.config_box.show()
            self.config_box.setEnabled(True)
            self.setFixedHeight(380)
            return

        self.qgis_project.projectManager.removeTab(0)
        self.qgis_project.update_project_layers()

        self.close()

    def signal_handler(self, val):

        if val[0] == "start":
            self.progress_bridge.progress_started.emit(val[1], val[2])
        elif val[0] == "update":
            self.progress_bridge.stage_line.emit(val[2])
            self.progress_bridge.progress_updated.emit(val[1])
        elif val[0] == "set_text":
            self.progress_bridge.progress_reset.emit()
            self.progress_bridge.stage_line.emit(val[1])
        elif val[0] == "finished":
            self.progress_bridge.finished.emit()
