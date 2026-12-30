"""Draw Figures 4, 5 and 7 of rare-strategies.html from saved results.

uv run --python 3.12 --with numpy --with matplotlib python docs/rare_strategies_figures.py OUTPUT_FOLDER
"""
import csv,json,sys
from pathlib import Path
import numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
if len(sys.argv)!=2: raise SystemExit('Pass an output folder')
ROOT=Path(__file__).resolve().parent.parent; RESULTS=ROOT/'results/routing_rl'
OUT=Path(sys.argv[1]); OUT.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(ROOT/'experiments/routing_rl'))
from long_analysis import delay,interval,SEEDS,STREAMS,ARMS,T
plt.rcParams.update({'font.family':'DejaVu Sans','axes.unicode_minus':True})
INK,SOFT,LINE,TEAL,RED,BLUE='#132f40','#435d70','#d5e0e1','#00786c','#c4431f','#4065b1'
c={(int(r['seed']),int(r['stream']),r['arm'],int(r['step'])):float(r['pooled']) for r in csv.DictReader(open(RESULTS/'long-20261230-112935-ef17fbcf/curves.csv'))}
m={(s,a):np.mean([[c[s,r,a,int(t)] for t in T] for r in STREAMS],axis=0) for s in SEEDS for a in ARMS}
D={a:np.array([delay(m[s,'is'],m[s,a]) for s in SEEDS]) for a in('mis','tis')}
fig=plt.figure(figsize=(22.94,7.10),dpi=100,facecolor='white')
def style(ax,title):
    ax.spines[['top','left','right']].set_visible(False); ax.spines['bottom'].set_color(LINE)
    ax.tick_params(length=0,labelsize=20,labelcolor=SOFT,pad=8); ax.grid(axis='y',color=LINE,lw=1.5); ax.set_axisbelow(True)
    ax.set_title(title,loc='left',fontsize=26,fontweight='bold',color=INK,pad=22)
    ax.set_xticks([0,32,64,96,128]); ax.set_xlim(0,128); ax.set_xlabel('RL update',fontsize=20,color=SOFT,labelpad=8)
a=fig.add_axes([.045,.16,.40,.68]); style(a,'Express probability')
I,M=[np.mean([m[s,x] for s in SEEDS],axis=0) for x in('is','mis')]
a.plot(T,I,color=TEAL,lw=4.5); a.plot(T,M,color=RED,lw=4.5,ls='--')
a.set_ylim(0,60); a.set_yticks([0,20,40,60],['0%','20%','40%','60%'])
a.text(76,40,'IS',color=TEAL,fontsize=22,fontweight='bold',ha='right'); a.text(80,25,'MIS',color=RED,fontsize=22,fontweight='bold')
b=fig.add_axes([.545,.16,.43,.68]); style(b,'Learning delay behind IS, in updates')
for k,col in(('mis',RED),('tis',BLUE)):
    q=np.array([interval(D[k][:,i]) for i in range(len(T))]); b.fill_between(T,q[:,1],q[:,2],color=col,alpha=.16,lw=0); b.plot(T,q[:,0],color=col,lw=4.5)
b.axhline(0,color=SOFT,lw=2.5,ls=':'); b.set_ylim(-.8,4.4); b.set_yticks(range(5))
b.text(8,3.3,'MIS (drops credit)',color=RED,fontsize=22,fontweight='bold'); b.text(44,.42,'TIS (caps credit)',color=BLUE,fontsize=22,fontweight='bold')
fig.savefig(OUT/'figure-5.png'); plt.close(fig)
q=json.load(open(RESULTS/'restore-20261230-095625-fd98015c/intervals.json'))
rows=[('Keep all credit (uncapped IS)',None,SOFT)]
for n,k,col,e in(('Protect lone express choices','residual',TEAL,(-.0028,-.0064,-.0001)),('Mask only lone express choices','reverse',RED,(-.0507,-.0682,-.0324)),('Mask all eligible choices (MIS)','gap',BLUE,(-.0606,-.0831,-.0379))):
    v=(-q[k][0],-q[k][2],-q[k][1]); assert tuple(round(x,4) for x in v)==e,(k,v); rows.append((n,v,col))
fig=plt.figure(figsize=(22.94,7.10),dpi=100,facecolor='white'); ax=fig.add_axes([.35,.2,.625,.56])
ax.spines[['top','left','right']].set_visible(False); ax.spines['bottom'].set_color(LINE); ax.grid(axis='x',color=LINE,lw=1.5); ax.set_axisbelow(True)
ax.set_xlim(-.105,.003); ax.set_ylim(3.5,-.5); ax.set_yticks([]); ticks=[-.1,-.08,-.06,-.04,-.02,0]
ax.set_xticks(ticks,[f'{t:.2f}'.replace('-','\u2212') for t in ticks]); ax.tick_params(length=0,labelsize=20,labelcolor=SOFT,pad=8)
ax.set_xlabel('Percentage points (pp)',fontsize=20,color=SOFT,labelpad=8); ax.axvline(0,color=SOFT,lw=2.5,ls=':')
for i,(n,v,col) in enumerate(rows):
    y=.2+.56*(1-(i+.5)/4); fig.text(.012,y,n,fontsize=22,color=INK,va='center')
    x,lo,hi=v or(0,0,0)
    if v: ax.plot([lo,hi],[i,i],color=col,lw=6,solid_capstyle='round')
    ax.plot(x,i,'o',ms=17,color=col,mec='white',mew=2,clip_on=False,zorder=5)
    ax.text(lo-.0022,i,f'{x:.4f}'.replace('-','\u2212') if v else 'Reference',color=col,fontsize=22,fontweight='bold',ha='right',va='center',bbox=dict(fc='white',ec='none',pad=3))
fig.text(.012,.865,'Credit rule',fontsize=26,fontweight='bold',color=INK,va='center'); fig.text(.35,.865,'Time-averaged express probability relative to IS',fontsize=26,fontweight='bold',color=INK,va='center')
fig.savefig(OUT/'figure-7.png')
fig=plt.figure(figsize=(22.94,7.10),dpi=100,facecolor='white')
prompt=json.load(open(RESULTS/'20261229-204231-c4870044/prompts.json'))['train'][0]['prompt']
question,first,second,instruction=prompt.splitlines()
fig.text(.012,.88,'Example training prompt',fontsize=26,fontweight='bold',color=INK,va='center')
fig.text(.012,.72,question.replace(' Both','\nBoth'),fontsize=22,color=INK,va='top',linespacing=1.6)
for y,choice,reward,col in((.45,first,1.25,TEAL),(.31,second,1,SOFT)):
    fig.text(.012,y,choice,fontsize=24,fontweight='bold',color=col,va='center'); fig.text(.415,y,f'Reward  {reward:.2f}',fontsize=22,color=col,ha='right',va='center')
fig.text(.012,.13,instruction,fontsize=22,color=INK,va='center')
fig.text(.47,.88,'Express probability after fine-tuning',fontsize=26,fontweight='bold',color=INK,va='center')
fig.text(.47,.745,'SFT data mix',fontsize=20,color=SOFT,va='center'); fig.text(.655,.745,'Model\'s express probability on new prompts',fontsize=20,color=SOFT,va='center')
cal=[r for r in csv.DictReader(open(ROOT/'results/routing_sft/20261229-011514-a8a65ab2/calibration.csv')) if r['epoch']=='2']
ax=fig.add_axes([.655,.06,.335,.62]); ax.set_axis_off(); ax.set_xlim(0,21); ax.set_ylim(1.5,-.5)
for i,pct in enumerate(('1','10')):
    fig.text(.47,.06+.62*(1-(i+.5)/2),f'{pct}% express\ndemonstrations',fontsize=22,fontweight='bold',color=INK,va='center',linespacing=1.4)
    for j,(seed,col) in enumerate((('1',TEAL),('2',BLUE))):
        v,=[100*float(r['mean']) for r in cal if r['seed']==seed and r['exposure_pct']==pct]
        y=i-.17+.34*j; ax.barh(y,v,height=.27,color=col); ax.text(v+.3,y,f'{v:.1f}%  (seed {seed})',fontsize=20,color=INK,va='center')
fig.savefig(OUT/'figure-4.png')
