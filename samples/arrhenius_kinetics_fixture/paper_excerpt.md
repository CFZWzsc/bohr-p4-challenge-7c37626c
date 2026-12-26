# Synthetic Kinetics Note: Thermal Activation and Intraparticle Diffusion in Porous Pellets

## Model Formulation

Under isothermal steady-state conditions with negligible external film resistance, the intrinsic first-order surface reaction rate constant $k_r$ follows the Arrhenius law (Eq. 1, node `ak-eq1`) with pre-exponential factor $A_0 = 2.5 \times 10^7\ \text{s}^{-1}$, apparent activation energy $E_a = 52.0\ \text{kJ/mol}$, universal gas constant $R = 8.314462618\ \text{J/(mol}\cdot\text{K)}$, and bed temperature $T = 450.0\ \text{K}$.

To assess internal mass-transfer limitation across a planar porous catalyst pellet of characteristic half-thickness $L_c = 200.0\ \mu\text{m}$ and effective intraparticle diffusivity $D_{\text{eff}} = 4.0 \times 10^{-6}\ \text{m}^2/\text{s}$, we evaluate the dimensionless second Damkohler number $\text{Da}$ (Eq. 2, node `ak-eq2`), defined as the ratio of characteristic reaction rate to intraparticle diffusion rate.

## Scope Limitations

Long-term coking deactivation behavior (parameter $\phi_d$) was outside the short-contact-time experimental run and is not reported in this synthetic excerpt; no numerical value or deactivation law is provided for $\phi_d$.
