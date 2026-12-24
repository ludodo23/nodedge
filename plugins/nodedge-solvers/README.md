# Nodedge solvers

Enable nodedge_solvers in Nodedge 0.9.0 alongside a dynamics plugin. Choose solvers.rk4 for classical fixed-step Runge–Kutta, solvers.euler for explicit Euler or solvers.scipy for SciPy solve_ivp using adaptive RK45 within each output interval. Discrete states are held constant during integration.

Choose a sufficiently small step for the dynamics. Euler can grow unstable even on a bounded physical system. The simulation clock and output sample grid belong to Nodedge. Solver methods are supplied only by the plugin.
