"""uv run --with matplotlib python docs/routing_figures.py (local results required)."""
import csv
import json
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle
import numpy as np

OUT = Path(__file__).resolve().parent / "routing"
OUT.mkdir(exist_ok=True)
DATA = OUT.parents[1] / "results"
RL = DATA / "routing_rl"
REP = RL / "20261229-204231-c4870044"
REST = RL / "restore-20261230-095625-fd98015c"
SCREEN = RL / "score-20261230-095735-3c826551"
INK, GRAY, GRID = "#132e40", "#486174", "#dbe4e6"
TEAL, BLUE, RED = "#00786d", "#4166b1", "#c34721"
plt.rcParams.update({"font.size": 12, "text.color": INK, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.spines.left": False,
                     "axes.edgecolor": GRID, "xtick.color": GRAY, "ytick.color": GRAY,
                     "xtick.major.size": 0, "ytick.major.size": 0, "pdf.fonttype": 42})


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def page(stage, title, subtitle):
    fig = plt.figure(figsize=(14, 7.875))
    fig.text(.055, .92, "ROUTING    /    QWEN3-8B", weight="bold", color=TEAL)
    fig.text(.945, .92, stage.upper(), ha="right", color=TEAL, weight="bold")
    fig.text(.053, .81, title, fontsize=26, weight="bold")
    fig.text(.055, .747, subtitle, fontsize=14, color=GRAY)
    return fig


def save(fig, pdf, name, takeaway, note):
    fig.add_artist(Rectangle((.05, .045), .90, .144, color="#edf5f3", lw=0))
    fig.text(.069, .13, takeaway, fontsize=14, weight="bold")
    fig.text(.069, .078, note, fontsize=12, color=GRAY)
    fig.canvas.draw()
    for label in fig.texts:
        assert fig.bbox.contains(*label.get_window_extent().get_points()[1]), label.get_text()
    fig.savefig(OUT / (name + ".png"), dpi=180)
    pdf.savefig(fig)
    plt.close(fig)


def setup(pdf):
    fig = page("01    /    Task design", "A single token chooses the delivery service",
               "Both services reach the same destination. Demonstrations set the initial preference. RL gives express a higher reward.")
    fig.text(.055,.65,"Example training prompt",weight="bold",fontsize=16)
    prompt = json.loads((REP/"prompts.json").read_text())["train"][0]["prompt"]
    question, a, b, instruction = prompt.splitlines()
    fig.text(.055,.58,question.replace(" Both", "\nBoth"),va="top",fontsize=13,linespacing=1.55)
    for y, choice, reward, color in [(.43,a,1.25,TEAL),(.36,b,1,GRAY)]:
        fig.text(.055,y,choice,color=color,weight="bold",fontsize=15)
        fig.text(.425,y,f"Reward  {reward:.2f}",ha="right",color=color,fontsize=14)
    fig.text(.055,.27,instruction,fontsize=13)
    data = rows(DATA/"routing_sft/20261229-011514-a8a65ab2/calibration.csv")
    fig.text(.523,.65,"Express probability after fine-tuning",weight="bold",fontsize=16)
    ax = fig.add_axes([.571,.31,.359,.285])
    for j, seed in enumerate(("1","2")):
        vals = [100*float(r["mean"]) for p in ("1","10") for r in data
                if r["epoch"]=="2" and r["seed"]==seed and r["exposure_pct"]==p]
        for k,v in enumerate(vals):
            y = 1-k + .16-j*.32
            ax.barh(y,v,height=.24,color=[TEAL,BLUE][j],label=f"Seed {seed}" if k==0 else None)
            ax.text(v+.26,y,f"{v:.2f}%",va="center")
    ax.set_yticks([1,0],["1%","10%"],weight="bold")
    ax.set(xlim=(0,17),ylim=(-.47,1.49),xticks=[])
    ax.spines["bottom"].set_visible(False)
    ax.legend(ncol=2,loc="upper right",frameon=False)
    fig.text(.524,.252,"Rows show the share of 3,200 demonstrations choosing express.",color=GRAY,fontsize=11.2)
    save(fig,pdf,"01-task","Choosing express in 32 versus 320 demonstrations created two distinct starting preferences.",
         "Calibration averages 500 held-out contexts in both orders. RL uses a separate panel and pools the two orders before sampling.")


def point(ax, y, triple, color):
    m,lo,hi = triple
    ax.plot([lo,hi],[y,y],color=color,lw=3,solid_capstyle="round")
    ax.scatter(m,y,color=color,s=85,edgecolor="white",zorder=4)


def learning(pdf):
    fig = page("02    /    Paired replication", "Masking slowed express learning more at 1% exposure",
               "Both methods used a sampler refreshed every 16 updates. Only masked importance sampling (MIS) dropped weights above 2×.")
    c = rows(REP/"curves.csv")
    fig.text(.07,.65,"Express probability at 1% exposure",weight="bold",fontsize=15)
    ax = fig.add_axes([.09,.307,.35,.298])
    ax.axvline(16,color=GRAY,ls=":",lw=1.5)
    ax.text(16.8,5.35,"Refresh",color=GRAY,fontsize=11)
    steps = range(0,33,4)
    for arm,col,label,style in [("is",TEAL,"Uncapped IS","o-"),("mis",RED,"MIS","s--")]:
        v = [np.mean([float(r["pooled"])*100 for r in c if r["arm"]==arm and
                      r["exposure"]=="1" and r["design"]=="pooled" and int(r["step"])==t]) for t in steps]
        assert round(v[-1],3)=={"is":5.344,"mis":5.100}[arm]
        ax.plot(steps,v,style,color=col,lw=2.5,ms=5,label=label)
    ax.set(xticks=range(0,33,8),ylim=(0,6),xlabel="RL update")
    ax.set_yticks(range(0,7,2), [f"{x}%" for x in range(0,7,2)])
    ax.legend(frameon=False,loc="upper left")
    ax.grid(axis="y",color=GRID)
    fig.text(.515,.65,"Time-averaged difference (MIS − IS)",weight="bold",fontsize=15)
    ax = fig.add_axes([.59,.307,.349,.298])
    ax.axvline(0,color=GRAY,ls="--")
    pairs = rows(REP/"pairs.csv")
    summary = rows(REP/"intervals.csv")
    for y,p,col in [(1,"1",RED),(0,"10",BLUE)]:
        diffs = sorted(float(r["pooled_diff_pp"]) for r in pairs if r["exposure"]==p and r["design"]=="pooled")
        r = next(r for r in summary if r["design"]==r["metric"]=="pooled" and r["exposure"]==p)
        stats = [float(r[k+"_pp"]) for k in ("mean","lo","hi")]
        assert len(diffs)==16 and np.isclose(np.mean(diffs),stats[0])
        ax.scatter(diffs,y+.23+np.arange(16)%3*.065,color=col,alpha=.63,s=26,lw=0)
        point(ax,y,stats,col)
        ax.text(stats[0],y-.24,f"{stats[0]:+.3f} pp",ha="center",color=col,weight="bold")
    ax.set(xlim=(-.18,.045),ylim=(-.42,1.58),xticks=[-.15,-.1,-.05,0],xlabel="Percentage points (pp)")
    ax.set_yticks([1,0],["1% SFT","10% SFT"])
    save(fig,pdf,"02-learning","All 16 pairs favored IS at 1% exposure. Express probability ended at 5.34% with IS and 5.10% with MIS.",
         "Small dots show paired runs. Large dots and lines show means and 95% bootstrap intervals across streams for two fixed SFT seeds.")


def credit(pdf):
    fig = page("03    /    Credit assignment","Most lost credit came from the only express draw",
               "One express choice among seven standard choices earns the largest advantage of any group of eight.")
    fig.text(.055,.645,"Example groups",weight="bold",fontsize=16)
    for y,n,label in [(.535,0,"No reward difference"),(.434,1,"One express  ·  +2.47"),(.333,2,"Two express  ·  +1.62 each")]:
        for i in range(8):
            x = .071+i*.032
            fig.text(x,y,"E" if i<n else "S",color="white" if i<n else GRAY,
                     weight="bold",ha="center",va="center",bbox=dict(boxstyle="circle,pad=.39",fc=TEAL if i<n else "#e8eef2",ec="none"))
        fig.text(.329,y,label,va="center",fontsize=11.5)
    fig.text(.055,.245,"E = express     S = standard     Numbers show express advantage.",color=GRAY,fontsize=11)
    data = rows(REP/"mask_audit.csv")
    fig.text(.555,.645,"Positive weight removed by MIS",weight="bold",fontsize=16)
    ax = fig.add_axes([.615,.33,.316,.267])
    for y,p in [(1,"1"),(0,"10")]:
        group = [r for r in data if r["design"]=="pooled" and r["exposure"]==p and r["arm"]=="mis"]
        total,kept,single = [sum(float(r[k]) for r in group) for k in ("is","mis","single_loss")]
        loss = 100*(1-kept/total)
        assert round(loss,2)==(18.25 if y else 2.21)
        if y:
            assert round(single/(total-kept)*100,1)==97
        ax.barh(y,loss,height=.4,color=BLUE)
        ax.barh(y,100*single/total,height=.4,color=TEAL)
        ax.text(loss+.4,y,f"{loss:.2f}%",va="center",weight="bold")
    ax.set(xlim=(0,22.5),ylim=(-.46,1.46),xticks=[])
    ax.spines["bottom"].set_visible(False)
    ax.set_yticks([1,0],["1% SFT","10% SFT"])
    fig.text(.557,.256,"■  Lone express",color=TEAL,weight="bold")
    fig.text(.74,.256,"■  Other express",color=BLUE,weight="bold")
    save(fig,pdf,"03-credit","At 1% exposure, lone express choices made up 162 of 170 masked draws and 97% of lost positive weight.",
         "Bars use the actual MIS runs. The mask checks the probability ratio, so a high advantage alone never triggers it.")


def restore(pdf):
    d = json.loads((REST/"intervals.json").read_text())
    fig = page("04    /    Selective restoration","Restoring lone express choices closed 95% of the gap",
               "In 16 fresh matched runs at 1% exposure, we changed which above-threshold express choices lost credit during training.")
    fig.text(.055,.638,"Credit rule",weight="bold",fontsize=15)
    fig.text(.43,.638,"Time-averaged express probability relative to MIS",weight="bold",fontsize=15)
    ax = fig.add_axes([.438,.313,.484,.28])
    ax.axvline(0,ls=":",color=GRAY)
    for y,(name,key,col) in enumerate([("Mask all eligible choices (MIS)",None,GRAY),
                                      ("Mask only lone express choices","reverse_residual",RED),
                                      ("Protect lone express choices","recovered",TEAL),
                                      ("Keep all credit (uncapped IS)","gap",BLUE)]):
        vals = d[key][:3] if key else [0,0,0]
        point(ax,y,vals,col)
        ax.text(vals[2]+.002,y,f"{vals[0]:+.4f}" if key else "Reference",va="center",color=col,weight="bold")
        fig.text(.055,.313+.28*(y+.5)/4,name,va="center",fontsize=13)
    ax.set(xlim=(-.003,.103),ylim=(-.5,3.5),yticks=[],xticks=np.arange(0,.101,.02),xlabel="Percentage points above MIS")
    ax.grid(axis="x",color=GRID)
    ax.set_axisbelow(True)
    assert round(100*d["recovered"][0]/d["gap"][0],1)==95.3
    assert round(100*d["reverse"][0]/d["gap"][0],1)==83.7
    save(fig,pdf,"04-restoration","The reverse test agreed. Masking only lone express choices reproduced 84% of the slowdown.",
         "Lines show paired 95% intervals. Each rule changes later updates and samples, so the two percentages need not sum to 100%.")


def precision(pdf):
    fig = page("05    /    Fixed-state replay", "FP8 made express more likely and masking less frequent",
               "We changed sampler precision while holding the trainer fixed over the first 16 updates at 1% exposure.")
    data = [r for r in rows(SCREEN/"summary.csv") if r["pct"]=="1"]
    for x,field,title,limit in [(.075,"q","Sampler probability of express",1.2),
                                 (.535,"lost","Expected positive weight lost to MIS",30)]:
        fig.text(x,.65,title,weight="bold",fontsize=15)
        ax = fig.add_axes([x+.043,.305,.343,.30])
        for j,(prefix,color) in enumerate([("b",BLUE),("f",TEAL)]):
            for i,row in enumerate(data):
                val = float(row[prefix+field])*100
                pos = i+(j-.5)*.35
                ax.bar(pos,val,width=.30,color=color)
                ax.text(pos,val+.035*limit,f"{val:.2f}%",ha="center",color=color,weight="bold")
                ax.text(pos,-limit*.09,["BF16","FP8"][j],ha="center",color=GRAY,fontsize=11)
        ax.set(ylim=(0,limit),xticks=[],yticks=[])
        for i in (0,1):
            ax.text(i,-limit*.23,f"Seed {i+1}",ha="center",weight="bold")
    save(fig,pdf,"05-precision","With FP8, the sampler produced about 29% more mixed groups in expectation for each seed.",
         "This replay measures sampling and credit at fixed trainer states. The FP8 probabilities also depended on the batch layout.")


if __name__ == "__main__":
    with PdfPages(OUT/"routing.pdf") as pdf:
        for render in (setup,learning,credit,restore,precision):
            render(pdf)
