# Nodedge dynamics

Install this distribution and a solver provider in Nodedge 0.9.0. Enable the nodedge_dynamics entry point and the provider in Plugin Manager. Restart and open View → Simulation Studio.

The mass-spring-damper example uses two independent scalar integrators and an acceleration block. The discrete example implements a first-order, strictly causal transfer function with a single sample delay. At each step the output is the stored state and the next state is pole times state plus gain times input. Coefficients are per sample. Changing the step changes the physical sample period.

The runtime supplies float inputs, simulated time in seconds and validated parameters. Signal units are display metadata. This package implements neither automatic unit conversion nor arbitrary legacy transfer-function orders.
