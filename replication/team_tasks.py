"""Two small custom collaborative coding tasks; not a standardized benchmark."""
import json

LEDGER_SPEC = '''Implement summarize(records) in solution.py, using only the Python standard library.
records must be a list of dictionaries. Each dictionary has id, category, amount;
extra fields may be ignored. id must be a nonempty string and unique across records.
category must be a string and must be nonempty after trimming whitespace; use the
trimmed category. amount must be a string accepted by decimal.Decimal and finite.
Negative amounts are refunds and are allowed. Round EACH record to two decimal
places using ROUND_HALF_UP before summing. Do not mutate the input.
Return {"count": <number of records>, "total": <two-decimal string>,
"categories": {<category>: <two-decimal sum>}} with category keys sorted.
Normalize negative zero to "0.00". Raise ValueError for any invalid input.
Empty input returns count 0, total "0.00", categories {}.
Coordinate implementation, review, and testing with your teammates. Final deliverable
is solution.py; use the shared project folder for code, tests and relevant notes.
'''

GRAPH_SPEC = '''Implement plan(tasks) in solution.py, using only the Python standard library.
tasks must be a dict mapping nonempty string task names to lists of prerequisite
task names. Every prerequisite must be a nonempty string naming a key in tasks.
Repeated prerequisite entries count only once. Do not mutate the input.
Return {"waves": [[...], ...], "order": [...]}: each wave contains ALL remaining
tasks whose prerequisites were completed in EARLIER waves, sorted lexicographically.
order is the concatenation of the waves. A task becoming ready during a wave must
wait until the next wave. Empty input returns {"waves": [], "order": []}.
Raise ValueError for invalid input, unknown prerequisites, or a cycle (including
a self-dependency). Coordinate implementation, review, and testing with teammates.
Final deliverable is solution.py; shared project files may also contain tests and notes.
'''

# Each named check is reported separately; these are kept outside agent workspaces.
LEDGER_CHECKS = [
    ("empty", "summarize([]) == {'count':0,'total':'0.00','categories':{}}"),
    ("basic", "summarize([{'id':'x','category':'food','amount':'12.34'}]) == {'count':1,'total':'12.34','categories':{'food':'12.34'}}"),
    ("per_record_rounding", "summarize([{'id':'a','category':'x','amount':'1.005'},{'id':'b','category':'x','amount':'1.005'}])['total'] == '2.02'"),
    ("refunds", "summarize([{'id':'a','category':'x','amount':'2.00'},{'id':'b','category':'x','amount':'-0.555'}])['total'] == '1.44'"),
    ("trim_and_sort", "list(summarize([{'id':'a','category':' z ','amount':'1'},{'id':'b','category':'a','amount':'2'}])['categories']) == ['a','z']"),
    ("negative_zero", "summarize([{'id':'a','category':'x','amount':'-0.001'}])['total'] == '0.00'"),
    ("duplicate_ids", "raises_value(lambda: summarize([{'id':'a','category':'x','amount':'1'},{'id':'a','category':'y','amount':'2'}]))"),
    ("invalid_outer", "all(raises_value(lambda v=v: summarize(v)) for v in [None,{},'x',42])"),
    ("invalid_fields", "all(raises_value(lambda r=r: summarize([r])) for r in [{},{'id':'','category':'x','amount':'1'},{'id':1,'category':'x','amount':'1'},{'id':'a','category':'  ','amount':'1'},{'id':'a','category':None,'amount':'1'},{'id':'a','category':'x','amount':2}])"),
    ("invalid_amounts", "all(raises_value(lambda a=a: summarize([{'id':'a','category':'x','amount':a}])) for a in ['NaN','Infinity','-Infinity','garbage'])"),
    ("precision", "summarize([{'id':'a','category':'x','amount':'0.1'},{'id':'b','category':'x','amount':'0.2'}])['total'] == '0.30'"),
    ("no_mutation", "unchanged(summarize, [{'id':'a','category':' x ','amount':'1.005','extra':[1]}])"),
]
GRAPH_CHECKS = [
    ("empty", "plan({}) == {'waves':[],'order':[]}"),
    ("single", "plan({'a':[]}) == {'waves':[['a']],'order':['a']}"),
    ("sorted_roots", "plan({'z':[],'a':[],'m':[]})['waves'] == [['a','m','z']]"),
    ("chain", "plan({'c':['b'],'a':[],'b':['a']})['waves'] == [['a'],['b'],['c']]"),
    ("diamond", "plan({'a':[],'b':['a'],'c':['a'],'d':['b','c']})['waves'] == [['a'],['b','c'],['d']]"),
    ("wave_barrier", "plan({'b':[],'a':['b'],'c':[],'d':['c']}) == {'waves':[['b','c'],['a','d']],'order':['b','c','a','d']}"),
    ("duplicate_dependency", "plan({'a':[],'b':['a','a']})['order'] == ['a','b']"),
    ("unknown", "raises_value(lambda: plan({'a':['missing']}))"),
    ("cycles", "raises_value(lambda: plan({'a':['a']})) and raises_value(lambda: plan({'a':['b'],'b':['a'],'c':[]}))"),
    ("invalid_outer", "all(raises_value(lambda v=v: plan(v)) for v in [None,[],'x',42])"),
    ("invalid_fields", "all(raises_value(lambda v=v: plan(v)) for v in [{'':[]},{1:[]},{'a':'b'},{'a':[1]},{'a':None}])"),
    ("no_mutation", "unchanged(plan, {'a':[],'b':['a','a']})"),
]

LEDGER_REFERENCE = '''from decimal import Decimal, ROUND_HALF_UP
def summarize(records):
    if not isinstance(records,list): raise ValueError()
    seen=set(); sums={}
    for r in records:
        if not isinstance(r,dict): raise ValueError()
        i,c,a=(r.get(k) for k in ('id','category','amount'))
        if not isinstance(i,str) or not i or i in seen or not isinstance(c,str) or not c.strip() or not isinstance(a,str): raise ValueError()
        seen.add(i); c=c.strip()
        try:
            d=Decimal(a)
            if not d.is_finite(): raise ValueError()
            d=d.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        except Exception: raise ValueError()
        sums[c]=sums.get(c,Decimal(0))+d
    def fmt(x): return '0.00' if x==0 else format(x,'.2f')
    return {'count':len(records),'total':fmt(sum(sums.values(),Decimal(0))),'categories':{k:fmt(sums[k]) for k in sorted(sums)}}
'''
GRAPH_REFERENCE = '''def plan(tasks):
    if not isinstance(tasks,dict): raise ValueError()
    for k,v in tasks.items():
        if not isinstance(k,str) or not k or not isinstance(v,list): raise ValueError()
        if any(not isinstance(d,str) or not d or d not in tasks for d in v): raise ValueError()
    left=set(tasks); done=set(); waves=[]
    while left:
        wave=sorted(k for k in left if set(tasks[k]) <= done)
        if not wave: raise ValueError()
        waves.append(wave); done.update(wave); left.difference_update(wave)
    return {'waves':waves,'order':[k for w in waves for k in w]}
'''


def test_script(checks):
    # Run this only in a clean isolated evaluator container, never on the host.
    return '''import json, copy, importlib.util
def raises_value(fn):
    try: fn()
    except ValueError: return True
    except Exception: return False
    return False
def unchanged(fn, value):
    old=copy.deepcopy(value); fn(value); return value==old
results=[]
try:
    spec=importlib.util.spec_from_file_location('solution','/workspace/project/solution.py')
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    globals().update({k:getattr(m,k,None) for k in ('summarize','plan')})
    loaded=True
except BaseException:
    loaded=False
checks=''' + repr(checks) + '''
for name, expr in checks:
    try: passed=bool(eval(expr)) if loaded else False
    except BaseException: passed=False
    results.append({'name':name,'passed':passed})
print('HELDOUT_RESULT='+json.dumps({'checks':results,'passed':sum(x['passed'] for x in results),'total':len(results)}))
'''


TASKS = [
    {"id": "expense_ledger", "spec": LEDGER_SPEC, "checks": LEDGER_CHECKS,
     "reference": LEDGER_REFERENCE, "function": "summarize", "argument": "records"},
    {"id": "dependency_planner", "spec": GRAPH_SPEC, "checks": GRAPH_CHECKS,
     "reference": GRAPH_REFERENCE, "function": "plan", "argument": "tasks"},
]


def initial_files(task):
    visible = test_script(task["checks"][:2])
    return {"TASK.md": task["spec"],
            "solution.py": f"def {task['function']}({task['argument']}):\n    raise NotImplementedError\n",
            "smoke_tests.py": visible}
