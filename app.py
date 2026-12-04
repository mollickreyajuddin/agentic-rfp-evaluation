import os, json, sqlite3, uuid, re
from datetime import datetime, date, timezone
from pathlib import Path
import requests
import streamlit as st
from pypdf import PdfReader

BASE=Path(__file__).parent
DB=BASE/'data'/'rfp_evaluation.db'
st.set_page_config(page_title='Agentic RFP Evaluation',page_icon='📊',layout='wide')
st.title('Agentic RFP Evaluation and Supplier Ranking')
st.caption('AI-assisted proposal review with transparent, deterministic scoring and ranking.')

def connect():
    con=sqlite3.connect(DB, timeout=30); con.row_factory=sqlite3.Row; con.execute('PRAGMA foreign_keys=ON'); return con

def load_criteria():
    with connect() as c: rows=c.execute('SELECT * FROM evaluation_criteria WHERE is_active=1 ORDER BY criterion_id').fetchall()
    cs=[dict(r) for r in rows]
    if not cs: raise ValueError('No active evaluation criteria. Activate at least one criterion in SQLite.')
    total=sum(float(x['weight']) for x in cs)
    if abs(total-100)>0.01: raise ValueError(f'Active criterion weights total {total:g}%, expected 100%. Update the database before evaluating.')
    return cs

def extract_pdf(upload):
    reader=PdfReader(upload)
    pages=[p.extract_text() or '' for p in reader.pages]
    text='\n'.join(pages).strip()
    if not text: raise ValueError('No selectable text found. Use a text-based PDF or OCR the document first.')
    return text[:100000]

def llm_evaluate(supplier_name, text, criteria):
    key=st.secrets.get('OPENAI_API_KEY', os.getenv('OPENAI_API_KEY',''))
    base=st.secrets.get('OPENAI_BASE_URL', os.getenv('OPENAI_BASE_URL','https://api.openai.com/v1')).rstrip('/')
    model=st.secrets.get('OPENAI_MODEL', os.getenv('OPENAI_MODEL','gpt-4o-mini'))
    if not key: raise RuntimeError('OPENAI_API_KEY is not configured. Add it to Streamlit secrets or the environment.')
    crit='\n'.join(f"{c['criterion_id']}: {c['name']} (max {c['max_score']}): {c['description']}" for c in criteria)
    prompt=f'''Evaluate the supplier proposal using only evidence present in the document. Return JSON only, with exactly one criteria item for every active criterion below. Each item must include criterion_id, score, max_score, justification, and evidence. Scores must be numeric and between 0 and the criterion maximum. If evidence is absent, score conservatively and state that in the evidence and justification. Do not invent facts. Top-level keys: supplier_name, criteria, risks (array of strings), overall_summary.\nSupplier: {supplier_name}\nActive criteria:\n{crit}\nProposal text:\n{text}'''
    response=requests.post(base+'/chat/completions',headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},json={'model':model,'temperature':0,'response_format':{'type':'json_object'},'messages':[{'role':'system','content':'You are a careful procurement proposal evaluator. Output valid JSON only.'},{'role':'user','content':prompt}]},timeout=90)
    response.raise_for_status()
    raw=response.json()['choices'][0]['message']['content']
    try: result=json.loads(raw)
    except json.JSONDecodeError:
        match=re.search(r'\{.*\}',raw,re.S)
        if not match: raise ValueError('LLM response did not contain valid JSON.')
        result=json.loads(match.group())
    return result

def normalize(result, supplier, criteria):
    warnings=[]
    if not isinstance(result,dict): result={}; warnings.append('LLM result was not an object; replaced with an empty result.')
    items=result.get('criteria',[])
    if not isinstance(items,list): items=[]; warnings.append('Criteria payload was malformed; treated as empty.')
    by_id={}
    for item in items:
        if isinstance(item,dict):
            try: by_id[int(item.get('criterion_id'))]=item
            except (TypeError,ValueError): warnings.append('Ignored a criterion item with an invalid criterion_id.')
    fixed=[]
    for c in criteria:
        item=by_id.get(int(c['criterion_id']))
        if item is None:
            warnings.append(f"{c['name']}: missing result filled with score 0.")
            item={}
        try: score=float(item.get('score',0))
        except (TypeError,ValueError): score=0; warnings.append(f"{c['name']}: malformed score replaced with 0.")
        if score<0 or score>float(c['max_score']):
            score=min(max(score,0),float(c['max_score'])); warnings.append(f"{c['name']}: out-of-range score clipped to {score:g}.")
        fixed.append({'criterion_id':int(c['criterion_id']),'criterion_name':c['name'],'score':score,'max_score':float(c['max_score']),'weight':float(c['weight']),'justification':str(item.get('justification') or 'No justification supplied.'),'evidence':str(item.get('evidence') or 'No supporting evidence supplied.')})
    return {'supplier_name':supplier,'criteria':fixed,'risks':result.get('risks',[]) if isinstance(result.get('risks',[]),list) else [],'overall_summary':str(result.get('overall_summary','')),'warnings':warnings}

def score_and_rank(results, criteria, metadata):
    for r in results:
        r['absolute_score']=sum((x['score']/x['max_score'])*x['weight'] for x in r['criteria'])
    for c in criteria:
        vals=[next(x['score'] for x in r['criteria'] if x['criterion_id']==int(c['criterion_id'])) for r in results]
        benchmark=max(vals) if vals else 0
        for r in results:
            x=next(x for x in r['criteria'] if x['criterion_id']==int(c['criterion_id']))
            x['benchmark']=benchmark; x['gap']=x['score']-benchmark
            x['relative_percent']=(x['score']/benchmark*100) if benchmark>0 else 100.0
    for r in results:
        r['ppi']=sum(x['relative_percent']*x['weight'] for x in r['criteria'])/100
        m=metadata[r['supplier_name']]
        r.update({'submission_date':m['submission_date'],'experience_rating':m['experience_rating']})
    results.sort(key=lambda r:(-r['ppi'],r['submission_date'],-r['experience_rating'],r['supplier_name'].casefold()))
    for rank,r in enumerate(results,1): r['final_rank']=rank
    return results

def persist(run_id, results):
    with connect() as c:
        c.execute('INSERT INTO rfp_runs VALUES(?,?,?)',(run_id,datetime.now(timezone.utc).isoformat(),'completed'))
        for r in results:
            c.execute('INSERT INTO supplier_results VALUES(?,?,?,?,?,?,?,?)',(run_id,r['supplier_name'],r['submission_date'],r['experience_rating'],r['absolute_score'],r['ppi'],r['final_rank'],json.dumps(r,ensure_ascii=False)))

def available_runs():
    with connect() as c: return [dict(x) for x in c.execute('SELECT * FROM rfp_runs ORDER BY created_at DESC')]

def read_run(run_id):
    with connect() as c: return [json.loads(x['result_json']) for x in c.execute('SELECT result_json FROM supplier_results WHERE rfp_run_id=? ORDER BY final_rank',(run_id,))]

try: criteria=load_criteria()
except Exception as e: st.error(str(e)); st.stop()
with st.sidebar:
    st.header('Active criteria')
    st.dataframe([{'Criterion':c['name'],'Weight':f"{c['weight']:g}%",'Max':c['max_score']} for c in criteria],hide_index=True,use_container_width=True)
    st.caption('Weights must total 100%. Edit evaluation_criteria in SQLite to change policy.')
tabs=st.tabs(['Evaluate suppliers','Past runs'])
with tabs[0]:
    st.subheader('Submit proposals')
    files=st.file_uploader('Upload supplier proposal PDFs',type=['pdf'],accept_multiple_files=True)
    metadata={}
    if files:
        st.caption('Enter one metadata row for each uploaded proposal.')
        cols=st.columns(3)
        for i,f in enumerate(files):
            with st.expander(f.name,expanded=True):
                name=st.text_input('Supplier name',value=Path(f.name).stem.replace('_',' ').title(),key=f'name{i}')
                c1,c2=st.columns(2)
                with c1: d=st.date_input('Submission date',value=date.today(),key=f'date{i}')
                with c2: exp=st.number_input('Historical experience rating (0-10)',min_value=0.0,max_value=10.0,value=5.0,step=.5,key=f'exp{i}')
                if name.strip():
                    if name.strip() in metadata: st.warning('Supplier names must be unique within a batch.')
                    metadata[name.strip()]={'submission_date':d.isoformat(),'experience_rating':float(exp)}
    if st.button('Evaluate batch',type='primary',disabled=not files):
        if len(metadata)!=len(files): st.error('Provide a unique supplier name for every uploaded PDF.')
        else:
            evaluated=[]; all_warnings=[]
            progress=st.progress(0)
            for i,f in enumerate(files):
                supplier=next((n for n in metadata if n==st.session_state.get(f'name{i}','').strip()),None)
                try:
                    text=extract_pdf(f)
                    raw=llm_evaluate(supplier,text,criteria)
                    r=normalize(raw,supplier,criteria); r['source_file']=f.name
                    evaluated.append(r); all_warnings.extend([f"{supplier}: {w}" for w in r['warnings']])
                except Exception as e: all_warnings.append(f'{supplier or f.name}: {type(e).__name__}: {e}')
                progress.progress((i+1)/len(files))
            if evaluated:
                ranked=score_and_rank(evaluated,criteria,metadata)
                run_id='RFP-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6].upper()
                persist(run_id,ranked)
                st.session_state['last_run']=run_id
                st.session_state['last_warnings']=all_warnings
                st.success(f'Completed {len(ranked)} proposal(s). Run ID: {run_id}')
                if all_warnings:
                    with st.expander('Validation warnings'): st.write('\n'.join(all_warnings))
                st.rerun()
            elif all_warnings: st.error('No supplier was evaluated. Check the API key, PDF text, and model configuration.'); st.write('\n'.join(all_warnings))
    run_id=st.session_state.get('last_run')
    if run_id:
        current=read_run(run_id)
        st.subheader('Leaderboard')
        st.dataframe([{'Rank':r['final_rank'],'Supplier':r['supplier_name'],'Absolute score':round(r['absolute_score'],2),'PPI':round(r['ppi'],2),'Submission date':r['submission_date'],'Experience':r['experience_rating']} for r in current],hide_index=True,use_container_width=True)
        st.caption('Tie-break order: PPI descending, earlier submission date, experience rating descending, supplier name ascending.')
        for r in current:
            with st.expander(f"#{r['final_rank']} {r['supplier_name']} | score {r['absolute_score']:.2f} | PPI {r['ppi']:.2f}"):
                st.write(r.get('overall_summary',''))
                st.dataframe([{'Criterion':x['criterion_name'],'Score':x['score'],'Weight':x['weight'],'Benchmark':x['benchmark'],'Gap':x['gap'],'Relative %':round(x['relative_percent'],2),'Evidence':x['evidence'],'Justification':x['justification']} for x in r['criteria']],hide_index=True,use_container_width=True)
                if r.get('risks'): st.write('Risks: '+'; '.join(r['risks']))
        payload={'rfp_run_id':run_id,'created_at':datetime.now(timezone.utc).isoformat(),'criteria':criteria,'ranking_rule':'PPI desc, submission date asc, experience desc, supplier name asc','suppliers':current,'warnings':st.session_state.get('last_warnings',[])}
        st.download_button('Download complete run JSON',json.dumps(payload,indent=2,ensure_ascii=False),file_name=f'{run_id}.json',mime='application/json')
with tabs[1]:
    runs=available_runs()
    if not runs: st.info('No saved evaluation runs yet.')
    else:
        selected=st.selectbox('Select a run',[x['rfp_run_id'] for x in runs])
        past=read_run(selected)
        st.dataframe([{'Rank':r['final_rank'],'Supplier':r['supplier_name'],'Absolute score':round(r['absolute_score'],2),'PPI':round(r['ppi'],2),'Submitted':r['submission_date']} for r in past],hide_index=True,use_container_width=True)
        st.download_button('Download selected run JSON',json.dumps({'rfp_run_id':selected,'suppliers':past},indent=2),file_name=f'{selected}.json',mime='application/json')

