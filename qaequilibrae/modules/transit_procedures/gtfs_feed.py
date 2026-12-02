import csv
from dataclasses import dataclass
from io import TextIOWrapper
from zipfile import BadZipFile, ZipFile

from aequilibrae.transit.transit import Transit
from os.path import dirname, join

from qgis.PyQt import uic
from qgis.PyQt.QtCore import Qt, QDate
from qgis.PyQt.QtWidgets import QDialog, QTableWidgetItem

from qaequilibrae.modules.common_tools.auxiliary_functions import standard_path
from qaequilibrae.modules.common_tools.get_output_file_name import GetOutputFileName

FORM_CLASS, _ = uic.loadUiType(join(dirname(__file__), "forms/gtfs_feed.ui"))


@dataclass
class FeedSelection:
    path: str
    date: str
    agency: str
    description: str
    capacities: dict

    def builder(self, transit):
        feed = transit.new_gtfs_builder(agency=self.agency, file_path=self.path, description=self.description)
        feed.set_date(self.date)
        feed.set_capacities(self.capacities)
        return feed


class GTFSFeed(QDialog, FORM_CLASS):
    def __init__(self, qgis_project):
        QDialog.__init__(self)
        qgis_project.block_change_scenario()
        self.qgis_project = qgis_project
        self.setupUi(self)
        self.source_path = None
        self.path = standard_path()
        self.feed = None
        self.but_add.clicked.connect(self.return_feed)
        self.but_new_row.clicked.connect(self.new_route_capacities)
        self.default_capacities = {}
        self.service_day = None
        self.items = [self.but_add, self.service_calendar]
        self.but_add.setVisible(False)
        self.service_calendar.setVisible(False)
        self.setFixedHeight(1)

        self.finished.connect(qgis_project.allow_change_scenario)

    def open_feed(self):
        formats = ["GTFS Feed(*.zip)"]
        source_path_file, _ = GetOutputFileName(
            QDialog(),
            self.tr("Target GTFS Feed"),
            formats,
            ".zip",
            self.path,
        )
        if not source_path_file:
            return False
        try:
            self.set_data(source_path_file)
        except (BadZipFile, OSError, ValueError, KeyError, csv.Error) as error:
            self.qgis_project.iface_error_message(str(error), self.tr("Could not read GTFS calendar"))
            return False
        return True

    def set_data(self, source_path_file):
        for item in self.items:
            item.setVisible(not item.isVisible())
        self.setMinimumHeight(370)
        self.source_path = source_path_file
        # Preview the service-date range without opening a project transit database.
        dates = set()
        with ZipFile(source_path_file) as archive:
            for name, columns in (("calendar.txt", ("start_date", "end_date")), ("calendar_dates.txt", ("date",))):
                if name in archive.namelist():
                    with archive.open(name) as raw, TextIOWrapper(raw, encoding="utf-8-sig") as text:
                        for row in csv.DictReader(text):
                            dates.update(row[column] for column in columns)
        if not dates:
            raise ValueError(self.tr("The feed has no service dates."))
        start = QDate.fromString(min(dates), "yyyyMMdd")
        end = QDate.fromString(max(dates), "yyyyMMdd")
        if not start.isValid() or not end.isValid():
            raise ValueError(self.tr("The feed contains an invalid service date."))
        self.service_calendar.setDateRange(start, end)
        self.service_calendar.setSelectedDate(start)
        self.default_capacities = Transit.default_capacities
        self.tbl_capacities.clearContents()
        self.tbl_capacities.setRowCount(len(self.default_capacities.values()))
        for i, (key, val) in enumerate(self.default_capacities.items()):
            mode = QTableWidgetItem(str(key))
            mode.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.tbl_capacities.setItem(i, 0, mode)
            for j, v in enumerate(val):
                self.tbl_capacities.setItem(i, j + 1, QTableWidgetItem(str(v)))

    def return_feed(self):
        descr = self.led_description.text()
        ag = self.led_agency.text()
        if "" in [descr, ag]:
            self.qgis_project.iface_error_message(self.tr("Enter agency and description"))
            return

        date = self.service_calendar.selectedDate().toString("yyyy-MM-dd")

        caps = {}
        for row in range(self.tbl_capacities.rowCount()):
            key = self.tbl_capacities.item(row, 0).text()
            key = int(key) if key.isdigit() else key
            v1 = float(self.tbl_capacities.item(row, 1).text())
            v2 = float(self.tbl_capacities.item(row, 2).text())
            caps[key] = [v1, v2]

        self.feed = FeedSelection(self.source_path, date, ag, descr, caps)
        self.accept()

    def new_route_capacities(self):
        self.tbl_capacities.setRowCount(self.tbl_capacities.rowCount() + 1)
