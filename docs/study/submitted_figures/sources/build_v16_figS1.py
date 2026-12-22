#!/usr/bin/env python3
"""Version 16 (30 November 2026): appendix figure S1 (processing of the selected records), English.

This is build_dataflow.py of revision 09 (the script behind the figure S1 used from version 10 onwards) with four
documented changes and nothing else; counts, geometry, colours and checks are the original ones.
1. Wording: the A05 node says 'Autism-specific code' instead of 'Strict autism' (corresponding author's review of
   8 November 2026, as in the article and the other plates).
2. Paths: data directory and output directory come from the command line; the script no longer writes into its
   data directory (count provenance and geometry go to <output_dir>/qa) and no longer copies files from revision 05.
3. Language: English only (the journal files are English).
4. Font: Arial as before; where Arial is not installed, Liberation Sans (metric-compatible, same advance widths)
   is registered under that family name, so that line breaks and box fit are the same.
Run: python3 build_v16_figS1.py <data_dir> <output_dir>
     (<data_dir> = technical/data of version 14 or 12; outputs <output_dir>/figures/en/Figure_S1.(png|svg|pdf))

Original header: Editable scientific processing schematic, isolated expanded revision only. Applied
scientific-schematics SKILL.md, layout-format.md and renderer's node/edge/count-check workflow. Uses the original
08d source-family colours, cylinders and rounded boxes; all drawing is vector, not an image trace.
"""
import sys
from pathlib import Path
import json, hashlib, platform, shutil
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Ellipse, Rectangle

DATA=Path(sys.argv[1]).resolve(); BASE=Path(sys.argv[2]).resolve(); QA=BASE/'qa'
QA.mkdir(parents=True,exist_ok=True)
from matplotlib import font_manager as _fm
if not any(f.name=='Arial' for f in _fm.fontManager.ttflist):
    _lib=[f for f in _fm.fontManager.ttflist if f.name=='Liberation Sans']
    assert _lib,'neither Arial nor Liberation Sans is installed'
    for f in _lib:
        _fm.fontManager.ttflist.insert(0,_fm.FontEntry(fname=f.fname,name='Arial',style=f.style,variant=f.variant,weight=f.weight,stretch=f.stretch,size=f.size))
    print('Arial not installed: Liberation Sans registered under that family name')

grd=pd.read_csv(DATA/'grd_raw_rett_recount.csv')
sel=pd.read_csv(DATA/'grd_selected_definition.csv')
rem=pd.read_csv(DATA/'central_reporting_audit.csv',dtype={'code':str})
pie=pd.read_csv(DATA/'fig3a_pie.csv')
sur=json.loads((DATA/'flow_survey_source_audit.json').read_text())
ages=json.loads((DATA/'flow_p2_age_source_audit.json').read_text())
assert grd.year.tolist()==list(range(2019,2025))
assert (grd.eligible_any==grd.eligible_principal+grd.eligible_secondary_only).all()
assert (grd.rett_any==grd.rett_only_no_eligible+grd.rett_and_other_eligible).all()
hospital=sel.query("panel=='observed' and activity=='all' and position=='any'")
assert hospital.n_episodes_f84.sum()==grd.eligible_any.sum()
assert hospital.n_episodes_total_same_panel_activity.sum()==grd.all_episodes.sum()
assert set(sel.query("panel=='fixed65' and activity=='all' and position=='any'").hospitals_n)=={65}
assert sur['ENDIDE']['selected']==sur['ENDIDE']['adult_n']+sur['ENDIDE']['child_n']
assert sur['ENCAVI']['total_n']==sur['ENCAVI']['valid_n']+sur['ENCAVI']['item_codes']['8.0']+sur['ENCAVI']['item_codes']['9.0']
assert all(x['passed'] for x in sur['checks'])
assert [(x['year'],x['age_universe']) for x in ages]==[(y,'0–9 years' if y<2021 else '0–19 years') for y in range(2019,2026)]
a05=rem[rem.code.eq('05990022')].set_index('year');p2=rem[rem.code.eq('P2500500')].set_index('year')
assert a05.index.tolist()==list(range(2021,2026)) and p2.index.tolist()==list(range(2019,2026))
assert a05.national_months.eq(12).all() and a05.stable_n.eq(258).all() and p2.stable_n.eq(193).all()
assert a05.empty_rows.sum()==2

registry=[]
def val(k,n,source):
    registry.append({'key':k,'value':int(n),'source':source});return int(n)
V={}
for col in ['all_episodes','eligible_any','eligible_principal','eligible_secondary_only','rett_only_no_eligible','rett_and_other_eligible']:
    V[col]=val(col,grd[col].sum(),'grd_raw_rett_recount.csv; sum '+col+', 2019–2024')
for module,frame in [('a05',a05),('p2',p2)]:
    for year in [frame.index.min(),2021,2025]:
        for col in ['total','stable_n','reporting']:
            k=f'{module}_{year}_{col}'
            if k not in V: V[k]=val(k,frame.loc[year,col],f'central_reporting_audit.csv; {module}; {year}; {col}')
V['hospitals_fixed']=val('hospitals_fixed',65,"grd_selected_definition.csv; fixed65, all, any; hospitals_n (all years)")
V['hospitals_min']=val('hospitals_min',hospital.hospitals_n.min(),'grd_selected_definition.csv; observed, all, any; min hospitals_n')
V['hospitals_max']=val('hospitals_max',hospital.hospitals_n.max(),'grd_selected_definition.csv; observed, all, any; max hospitals_n')
V['adult']=val('adult',sur['ENDIDE']['adult_n'],'flow_survey_source_audit.json; ENDIDE.adult_n')
V['child']=val('child',sur['ENDIDE']['child_n'],'flow_survey_source_audit.json; ENDIDE.child_n')
V['encavi_total']=val('encavi_total',sur['ENCAVI']['total_n'],'flow_survey_source_audit.json; ENCAVI.total_n')
V['encavi_valid']=val('encavi_valid',sur['ENCAVI']['valid_n'],'flow_survey_source_audit.json; ENCAVI.valid_n')
V['encavi_excluded']=val('encavi_excluded',sur['ENCAVI']['total_n']-sur['ENCAVI']['valid_n'],'flow_survey_source_audit.json; total_n − valid_n')
for y in [2019,2025]: V[f'pie{y}']=val(f'pie{y}',pie.loc[pie.year.eq(y),'pie_harmonised_n'].item(),f'fig3a_pie.csv; {y}; pie_harmonised_n')
pd.DataFrame(registry).drop_duplicates('key').to_csv(QA/'Figure_S1_dataflow_count_provenance.csv',index=False)

plt.rcParams.update({'font.family':'Arial','font.size':8.2,'svg.fonttype':'none','pdf.fonttype':42,'axes.unicode_minus':False})
INK='#222222'; MUTED='#505050'; RED='#B02A1A'
COL=['#0B5FA5','#0E7C7B','#1F7A3C','#6A4C93']
FILL=['#e9f1fa','#e5f4f3','#e9f4ed','#efeaf7']
W,H=175,190
nodes_all={}; exportqa={}

def draw(lang):
    fig=plt.figure(figsize=(W/25.4,H/25.4),facecolor='white')
    ax=fig.add_axes([0,0,1,1]);ax.set_xlim(0,W);ax.set_ylim(0,H);ax.axis('off')
    nodes=[];texts=[];edges=[]
    def n(k):return f'{V[k]:,}'.replace(',','.' if lang=='es' else ',')
    def tr(en,es):return en if lang=='en' else es
    def txt(x,y,s,fs=8.2,ha='center',va='center',color=INK,weight='normal'):
        t=ax.text(x,y,s,fontsize=fs,ha=ha,va=va,color=color,fontweight=weight,linespacing=1.15);texts.append(t);return t
    def node(key,x,y,w,h,label,c,fill='white',source=False,fs=8.2):
        # Physical mm geometry, following the schematic renderer's bounded boxes.
        if source:
            ax.add_patch(Rectangle((x-w/2,y-h/2+1),w,h-2,facecolor=fill,edgecolor=c,lw=1.1))
            ax.add_patch(Ellipse((x,y-h/2+1),w,2.6,facecolor=fill,edgecolor=c,lw=1.1))
            ax.add_patch(Rectangle((x-w/2+.18,y-h/2+1),w-.36,h-2,facecolor=fill,edgecolor='none'))
            ax.add_patch(Ellipse((x,y+h/2-1),w,2.6,facecolor=fill,edgecolor=c,lw=1.1))
        else:
            ax.add_patch(FancyBboxPatch((x-w/2,y-h/2),w,h,boxstyle='round,pad=0.1,rounding_size=1.2',facecolor=fill,edgecolor=c,lw=1.0))
        t=txt(x,y-.6 if source else y,label,fs=fs)
        nodes.append({'id':key,'x':x,'y':y,'width':w,'height':h,'label':label,'font_size':fs,'text_artist':t,'colour':c})
    def arr(x1,y1,x2,y2,c):
        ax.add_patch(FancyArrowPatch((x1,y1),(x2,y2),arrowstyle='-|>',mutation_scale=10,color=c,lw=1.1,shrinkA=1,shrinkB=1));edges.append([x1,y1,x2,y2])
    txt(2,187,'a',fs=9.3,ha='left',weight='bold')
    for x,c,f,title in zip([30,87.5,145],COL[:3],FILL[:3],[tr('GRD · hospital activity','GRD · actividad hospitalaria'),tr('A05 · annual entries','A05 · ingresos anuales'),tr('P2 · December follow-up','P2 · seguimiento en diciembre')]):
        ax.add_patch(FancyBboxPatch((x-27,79),54,101,boxstyle='round,pad=0,rounding_size=2',facecolor=f,edgecolor='none'))
        txt(x,176.8,title,fs=8.8,color=c,weight='bold')
    node('grd_source',30,165,49,16,tr(f'2019–2024\n{n("all_episodes")} episodes',f'2019–2024\n{n("all_episodes")} episodios'),COL[0],source=True)
    node('grd_eligible',30,141,49,24,tr(f'Eligible F84 codes¹\n{n("eligible_any")} episodes retained\n{n("rett_only_no_eligible")} with Rett and no eligible code\nexcluded; {n("rett_and_other_eligible")} with Rett and another\neligible code retained',f'Códigos F84 elegibles¹\n{n("eligible_any")} episodios incluidos\n{n("rett_only_no_eligible")} con Rett sin código elegible\nexcluidos; {n("rett_and_other_eligible")} con Rett y otro\ncódigo elegible incluidos'),COL[0],fs=8.0)
    node('grd_position',30,115,49,20,tr(f'Principal: {n("eligible_principal")}\nExclusively secondary: {n("eligible_secondary_only")}\nMutually exclusive categories',f'Principal: {n("eligible_principal")}\nSolo secundario: {n("eligible_secondary_only")}\nCategorías excluyentes'),COL[0])
    node('grd_outputs',30,92,49,21,tr(f'{n("hospitals_fixed")} fixed / {n("hospitals_min")}–{n("hospitals_max")} observed hospitals\nCoding-depth strata\nInpatient / day-case surgery\nMatching activity denominator',f'{n("hospitals_fixed")} hospitales fijos / {n("hospitals_min")}–{n("hospitals_max")} observados\nEstratos de profundidad de códigos\nHospitalización / cirugía ambulatoria\nDenominador de actividad propio'),COL[0],fs=7.7)
    node('a05_source',87.5,165,49,16,tr('2021–2025 · code 05990022\nEstablishment-month records','2021–2025 · código 05990022\nRegistros establecimiento-mes'),COL[1],source=True)
    node('a05_sum',87.5,141,49,24,tr(f'Autism-specific code\nSum known monthly totals\n{n("a05_2021_total")} (2021) to {n("a05_2025_total")} (2025)\nMissing cells remain missing',f'Autismo estricto\nSumar totales mensuales conocidos\n{n("a05_2021_total")} (2021) a {n("a05_2025_total")} (2025)\nCeldas vacías siguen faltantes'),COL[1])
    node('a05_panel',87.5,115,49,20,tr(f'{n("a05_2021_stable_n")} stable establishments\n≥1 code row each year\n{n("a05_2021_reporting")} → {n("a05_2025_reporting")} annual reporters',f'{n("a05_2021_stable_n")} establecimientos estables\n≥1 fila del código cada año\n{n("a05_2021_reporting")} → {n("a05_2025_reporting")} reportantes anuales'),COL[1])
    node('a05_outputs',87.5,92,49,21,tr('Annual flow\nObserved and stable panels\nAge and sex summaries\nAnnual row ≠ full monthly reporting', 'Flujo anual\nPaneles observado y estable\nResúmenes por edad y sexo\nFila anual ≠ reporte mensual completo'),COL[1],fs=7.9)
    node('p2_source',145,165,49,16,tr('2019–2025 · code P2500500\nAutism among NANEAS','2019–2025 · código P2500500\nAutismo en NANEAS'),COL[2],source=True)
    node('p2_select',145,141,49,24,tr('Select December cut\n2019–2020: ages 0–9 years\n2021–2025: ages 0–19 years\nAge-definition break in 2021','Seleccionar corte de diciembre\n2019–2020: 0–9 años\n2021–2025: 0–19 años\nQuiebre de edad en 2021'),COL[2])
    node('p2_panel',145,115,49,20,tr(f'{n("p2_2019_stable_n")} stable establishments\nDecember code row every year\n2019–2025 membership',f'{n("p2_2019_stable_n")} establecimientos estables\nFila del código cada diciembre\nPertenencia durante 2019–2025'),COL[2])
    node('p2_outputs',145,92,49,21,tr(f'December stock, not a flow\n{n("p2_2021_total")} (2021) to {n("p2_2025_total")} (2025)\nObserved / stable / under-10\nJune and December never summed',f'Stock de diciembre, no flujo\n{n("p2_2021_total")} (2021) a {n("p2_2025_total")} (2025)\nObservado / estable / menores de 10\nJunio y diciembre no se suman'),COL[2],fs=7.9)
    for x,c in zip([30,87.5,145],COL):
        arr(x,157,x,153,c);arr(x,129,x,125,c);arr(x,105,x,102.5,c)
    txt(87.5,74.5,tr('Parallel processing; no person-level linkage or observed care cascade','Procesamiento paralelo; sin enlace individual ni cascada asistencial observada'),fs=8.6,color=RED,weight='bold')
    txt(2,67.5,'b',fs=9.3,ha='left',weight='bold')
    ax.add_patch(FancyBboxPatch((3,10),169,53,boxstyle='round,pad=0,rounding_size=2',facecolor=FILL[3],edgecolor='none'))
    node('pie_source',23,52,35,17,'PIE\n2019–2025',COL[3],source=True,fs=8.6)
    node('pie_harmonise',81,52,66,17,tr('Historical ASD + ASD–Asperger\n2019–2023 categories combined\nSINACES source from 2024','TEA + TEA–Asperger históricos\nCategorías 2019–2023 combinadas\nFuente SINACES desde 2024'),COL[3],fs=8.2)
    node('pie_outputs',147,52,44,17,tr(f'Students by year\n{n("pie2019")} → {n("pie2025")}','Estudiantes por año\n'+n('pie2019')+' → '+n('pie2025')),COL[3],fs=8.5)
    arr(40.5,52,47.5,52,COL[3]);arr(114,52,125,52,COL[3])
    node('survey_source',44.5,26,77,26,tr(f'ENDIDE 2022\n≥18 years: {n("adult")} · 2–17 years: {n("child")}\nENCAVI 2023–2024\n≥15 years: {n("encavi_total")} respondents',f'ENDIDE 2022\n≥18 años: {n("adult")} · 2–17 años: {n("child")}\nENCAVI 2023–2024\n≥15 años: {n("encavi_total")} participantes'),COL[3],source=True,fs=8.3)
    node('survey_design',131,26,76,26,tr(f'ENDIDE: complete autism item in both domains\nENCAVI: {n("encavi_valid")} valid; {n("encavi_excluded")} excluded²\nDomain analysis: weights, strata and clusters\nWeighted proportions and design-based 95% CIs',f'ENDIDE: ítem completo en ambos dominios\nENCAVI: {n("encavi_valid")} válidas; {n("encavi_excluded")} excluidas²\nPonderadores, estratos y conglomerados\nProporciones e IC del 95% según diseño'),COL[3],fs=7.9)
    arr(83,26,93,26,COL[3])
    txt(87.5,5,tr('Arrows indicate data transformations within each source, not movement of people.','Las flechas indican transformaciones dentro de cada fuente, no desplazamientos de personas.'),fs=8,color=MUTED)
    fig.canvas.draw();renderer=fig.canvas.get_renderer()
    problems=[]
    for nd in nodes:
        t=nd['text_artist'];b=t.get_window_extent(renderer);ll=ax.transData.transform((nd['x']-nd['width']/2,nd['y']-nd['height']/2));ur=ax.transData.transform((nd['x']+nd['width']/2,nd['y']+nd['height']/2))
        if b.x0<ll[0]+1 or b.x1>ur[0]-1 or b.y0<ll[1]+1 or b.y1>ur[1]-1:problems.append({'node':nd['id'],'issue':'text outside box'})
    for i,t in enumerate(texts):
        b=t.get_window_extent(renderer)
        if b.x0<0 or b.y0<0 or b.x1>fig.bbox.x1 or b.y1>fig.bbox.y1:problems.append({'text':t.get_text(),'issue':'text outside canvas'})
        for s in texts[:i]:
            if b.overlaps(s.get_window_extent(renderer)):problems.append({'text':t.get_text(),'other':s.get_text(),'issue':'text overlaps'})
    exportqa[lang]={'width_mm':W,'height_mm':H,'min_font_pt':min(t.get_fontsize() for t in texts),'node_count':len(nodes),'arrows':len(edges),'layout_problems':problems}
    nodes_all[lang]={'nodes':[{k:v for k,v in nd.items() if k!='text_artist'} for nd in nodes],'edges':edges}
    out=BASE/'figures'/lang;out.mkdir(parents=True,exist_ok=True)
    for ext in ['svg','pdf','png']:fig.savefig(out/f'Figure_S1.{ext}',dpi=600,facecolor='white')
    fig.savefig(QA/f'Figure_S1_{lang}_preview.png',dpi=150)
    plt.close(fig)
    return problems

problems=draw('en')
(QA/'Figure_S1_dataflow_geometry_en.json').write_text(json.dumps(nodes_all,ensure_ascii=False,indent=2))
sources=['grd_raw_rett_recount.csv','grd_selected_definition.csv','central_reporting_audit.csv','fig3a_pie.csv','flow_survey_source_audit.json','flow_p2_age_source_audit.json']
exportqa['source_sha256']={p:hashlib.sha256((DATA/p).read_bytes()).hexdigest() for p in sources}
exportqa['runtime']={'python':platform.python_version(),'matplotlib':matplotlib.__version__,'pandas':pd.__version__}
exportqa['checks']={'grd_position_partition':True,'grd_Rett_partition':True,'grd_raw_vs_aggregate':True,'ENDIDE_domains_sum':True,'ENCAVI_valid_excluded_sum':True,'P2_all_seven_age_dictionaries':True,'stable_membership_sizes':True,'canvas_text_overlap_checked':True}
(QA/'Figure_S1_dataflow_automated_QA.json').write_text(json.dumps(exportqa,ensure_ascii=False,indent=2))
if problems:raise SystemExit(json.dumps(problems,ensure_ascii=False,indent=2))
print('Figure S1 (English) exported; exact count partitions and layout checks passed.')
