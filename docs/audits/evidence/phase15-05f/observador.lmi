# ControlLab Web — Condição LMI Passiva (.lmi)
# Template inferido: ts_pdc_relaxed
system ts (unmeasured_observer)
index i in 1..Nm
index j in 1..Nm
index k in 1..K
param alpha = 0.2
var P sym(n)
var N[i] rect(n, p)
P > 0
forall i, k:
  He(P * (Am[i] + dA[k]) - N[i] * (Cm[i] + dC[k])) + 2*alpha*P < 0
forall i, j, k where j > i:
  He(P * (Am[i] + Am[j] + 2*dA[k]) - N[i] * (Cm[j] + dC[k]) - N[j] * (Cm[i] + dC[k])) + 4*alpha*P < 0
recover L[i] = inv(P) * N[i]