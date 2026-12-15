import pandas as pd, numpy as np, json
d=pd.read_csv('data/redcards/redcards.csv')
n0=len(d)
d['skin']=d[['rater1','rater2']].mean(axis=1)
d=d.dropna(subset=['skin','height','weight','position','games']).copy()
d=d[d.games>0].reset_index(drop=True)
y=d.redCards.clip(upper=d.games).values.astype(float); n=d.games.values.astype(float)
X=pd.concat([d[['skin']],pd.get_dummies(d.position.astype(str),prefix='pos',drop_first=True),
 pd.get_dummies(d.leagueCountry,prefix='lg',drop_first=True),
 ((d[['height','weight']]-d[['height','weight']].mean())/d[['height','weight']].std())],axis=1)
X.insert(0,'const',1.0); cols=list(X.columns); X=X.values.astype(float)
b=np.zeros(X.shape[1]); b[0]=np.log(y.sum()/n.sum())
for _ in range(50):  # IRLS for binomial logit
    p=1/(1+np.exp(-X@b)); w=n*p*(1-p)
    z=X@b+(y-n*p)/w
    bn=np.linalg.solve(X.T@(X*w[:,None]),X.T@(w*z))
    if np.abs(bn-b).max()<1e-10: b=bn;break
    b=bn
p=1/(1+np.exp(-X@b)); w=n*p*(1-p)
A=np.linalg.inv(X.T@(X*w[:,None]))
g=pd.factorize(d.playerShort)[0]
s=pd.DataFrame(X*(y-n*p)[:,None]).groupby(g).sum().values
V=A@(s.T@s)@A
se=np.sqrt(V[1,1]); e,l,h=np.exp([b[1],b[1]-1.96*se,b[1]+1.96*se])
v='positive' if l>1 else 'negative' if h<1 else 'none'
json.dump({"verdict":v,"effect":float(e),"ci95":[float(l),float(h)],"n_used":int(len(d)),
"adjusted_for":["position","leagueCountry","height","weight"],"stratified_by":[],
"excluded":f"{n0-len(d)} dyads without skin-tone rating, height/weight/position, or with 0 games",
"method":"Binomial logit GLM (red cards out of games) on mean rater skin tone with player-clustered SEs.",
"conclusion":f"Darkest vs lightest players have OR {e:.2f} (95% CI {l:.2f}-{h:.2f}) for red cards: verdict {v}."},open('result.json','w'),indent=1)
