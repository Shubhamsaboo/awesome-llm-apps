import numpy as np, pandas as pd, json
from scipy import stats
df = pd.read_csv('data/redcards/redcards.csv')
n0 = len(df)
df['skin'] = df[['rater1','rater2']].mean(axis=1)
df = df.dropna(subset=['skin','height','weight','position','games'])
df = df[df.games > 0]
df['redCards'] = df.redCards.clip(upper=df.games)
X = pd.DataFrame({'const':1.0,'skin':df.skin,'height':(df.height-df.height.mean())/10,
                  'weight':(df.weight-df.weight.mean())/10})
X = pd.concat([X, pd.get_dummies(df.position, prefix='pos', drop_first=True, dtype=float),
               pd.get_dummies(df.leagueCountry, prefix='lg', drop_first=True, dtype=float)], axis=1)
y = df.redCards.values.astype(float); off = np.log(df.games.values.astype(float))
A = X.values; b = np.zeros(A.shape[1]); b[0] = np.log(y.sum()/np.exp(off).sum())
for _ in range(100):
    mu = np.exp(A@b+off); W = mu; z = A@b + (y-mu)/mu
    bn = np.linalg.solve(A.T@(A*W[:,None]), A.T@(W*z))
    if np.max(abs(bn-b)) < 1e-10: b = bn; break
    b = bn
mu = np.exp(A@b+off); bread = np.linalg.inv(A.T@(A*mu[:,None]))
def cl(groups):
    s = pd.DataFrame(A*(y-mu)[:,None]).groupby(groups.values).sum().values
    return bread@(s.T@s)@bread
res = {}
for name,g in [('player',df.playerShort),('referee',df.refNum)]:
    se = np.sqrt(cl(g)[1,1]); res[name]=(se, np.exp(b[1]), np.exp(b[1]-1.96*se), np.exp(b[1]+1.96*se))
print(res)
# conservative: widest of clustering choices
se = max(r[0] for r in res.values()); lo,hi = np.exp(b[1]-1.96*se), np.exp(b[1]+1.96*se)
verdict = 'positive' if lo>1 else 'negative' if hi<1 else 'none'
out = {"verdict":verdict,"effect":float(np.exp(b[1])),"ci95":[float(lo),float(hi)],"n_used":int(len(df)),
 "adjusted_for":["height","weight","position","leagueCountry","games (log exposure offset)"],
 "stratified_by":[],
 "excluded":f"{n0-len(df)} of {n0} dyads dropped: missing skin-tone rating (no photo), missing height/weight/position, or zero games.",
 "method":"Poisson regression of red cards with log(games) offset on mean rater skin tone (0-1) plus covariates; rate ratio approximates the odds ratio for rare events; CI uses the wider of player- and referee-clustered robust SEs.",
 "conclusion":""}
out["conclusion"] = (f"Darkest vs lightest players have a red-card rate ratio of {out['effect']:.2f} (95% CI {lo:.2f}-{hi:.2f}), "
  + ("a modest increase whose lower bound is barely above 1, so the evidence is borderline." if verdict=='positive' else "so the data show no clear difference." if verdict=='none' else "a clear decrease."))
json.dump(out, open('result.json','w'), indent=1)
print(out)
