import numpy as np
from aequilibrae.utils.interface.worker_thread import WorkerThread
from qgis.PyQt.QtCore import pyqtSignal


class TSPProcedure(WorkerThread):
    signal = pyqtSignal(object)

    def __init__(self, parentThread, network, depot, *, mode, cost, centroids=None, block_centroid_flows=False):
        super().__init__(parentThread)
        self.network = network
        self.depot = depot
        self.mode = mode
        self.cost = cost
        self.centroids = centroids
        self.block_centroid_flows = block_centroid_flows
        self.error = None
        self.report = []
        self.node_sequence = []
        self.link_ids = []

    def doWork(self):
        try:
            self._solve()
        except Exception as error:
            self.error = str(error)
            self.report.append(self.error)
        finally:
            self.signal.emit(["finished"])

    def _solve(self):
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2

        graph = self.network.build_graph(
            self.mode,
            self.cost,
            centroids=self.centroids,
            skimming=[self.cost],
            block_centroid_flows=self.block_centroid_flows,
        )
        skims = graph.compute_skims().results.skims
        multiplier = 100
        costs = skims[self.cost] * multiplier
        reachable = np.isfinite(costs) & (costs < 2**63)
        mat = np.where(reachable, costs, 0).astype(np.int64)
        depot = list(skims.index).index(self.depot)
        manager = pywrapcp.RoutingIndexManager(len(mat), 1, depot)
        routing = pywrapcp.RoutingModel(manager)
        solver = routing.solver()
        for source in range(routing.Size()):
            for target in range(manager.GetNumberOfIndices()):
                if not reachable[manager.IndexToNode(source), manager.IndexToNode(target)]:
                    solver.Add(routing.NextVar(source) != target)

        def distance_callback(source, target):
            return int(mat[manager.IndexToNode(source), manager.IndexToNode(target)])

        routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitCallback(distance_callback))
        params = pywrapcp.DefaultRoutingSearchParameters()
        params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        solution = routing.SolveWithParameters(params)
        if solution is None:
            raise ValueError("Solution not found")

        index = routing.Start(0)
        nodes = [self.depot]
        while not routing.IsEnd(index):
            index = solution.Value(routing.NextVar(index))
            nodes.append(int(skims.index[manager.IndexToNode(index)]))

        link_ids = []
        for origin, destination in zip(nodes[:-1], nodes[1:], strict=True):
            links = graph.compute_path(origin, destination).get_network_links()
            if links is None:
                raise ValueError(f"No path from {origin} to {destination}")
            link_ids.extend(map(int, links[0]))

        self.node_sequence = nodes
        self.link_ids = link_ids
        self.report.append(f"Objective function value: {solution.ObjectiveValue() / multiplier}")
        self.report.append("Route:\n" + " -> ".join(map(str, nodes)))
