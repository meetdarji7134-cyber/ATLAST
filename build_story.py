from finance import simulate_versioned
from store import Store,CASE_ID
from geo import geography_data
from investigations import answer
from historical import evaluate
import tempfile,json,pathlib
root=pathlib.Path(__file__).resolve().parent

def build():
    data={}
    for cap in [400,800]:
        data[str(cap)]=[{k:v for k,v in simulate_versioned(days=i,capacity=cap).items() if k in ('order','cost','baseline','savings')} for i in range(31)]
    with tempfile.TemporaryDirectory() as tmp:
        db=Store(pathlib.Path(tmp)/'demo.sqlite')
        for h in (24,48,384):
            v=db.view(CASE_ID,h)
            answers=[]
            for q in ['Which facilities are exposed to this earthquake?', 'What tool recovery did TSMC report?', 'What was the verified real downtime of Fab A?', 'What happens if backup capacity falls by 50%?']:
                result=answer(v,q,geography=geography_data(v),plan=simulate_versioned(),compute=lambda f:simulate_versioned(**f))
                answers.append(dict(question=q,claims=[x['text'] for x in result['claims'][:2]],status=result['status'],source=next((x.get('url') for x in result['citations'] if (x.get('url') or '').startswith('https://')),None)))
            data[str(h)]=dict(answers=answers,allowed=v['approval']['allowed'])
    for month in ('april','may','june'):
        rows=evaluate('naka-'+month)['cases'][0]['comparisons']
        data[month]={x['id']: [x['comparable_forecast'],x['reported_outcome']] for x in rows if x['id'] in ('naka-200','naka-300','naka-shipments')}
    land=json.loads((root/'static/earth-land.json').read_text())['polygons']
    text=(root/'story.template').read_text().replace('__LAND__',json.dumps(land,separators=(',',':'))).replace('__DATA__',json.dumps(data).replace('</','<\\/'))
    (root/'portfolio').mkdir(exist_ok=True)
    (root/'portfolio/index.html').write_text(text)
if __name__=='__main__': build()
