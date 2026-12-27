import re
# new name, base, group, top mph, 0-to pull, color, size
NEW=[
 ('Luxury sedan','Compact sedan','Everyday',128,8.6,'2b2f3a',1.08),
 ('Family SUV','SUV','Everyday',110,7.4,'6d7f63',1.05),
 ('Electric hatchback','Hatchback','Everyday',100,9.5,'4fa3c7',.98),
 ('Coupe','Sports car','Performance',140,10.6,'c7443a',.98),
 ('Retro roadster','Convertible','Performance',118,8.2,'e3c34a',.92),
 ('Grand tourer','Supercar','Performance',176,14,'314f7a',1.04),
 ('Utility truck','Pickup','Trucks',92,6,'f0c419',1.1),
 ('Refrigerated truck','Box truck','Trucks',74,3.8,'eef1f3',1.0),
 ('Dump truck','Box truck','Trucks',66,3.3,'e0a526',1.06),
 ('Fuel tanker truck','Box truck','Trucks',70,3.4,'c9ced2',1.18),
 ('Car carrier','Flatbed truck','Trucks',68,3.1,'9aa4ad',1.32),
 ('Logging truck','Flatbed truck','Trucks',64,3,'7a5a3a',1.22),
 ('Heavy hauler','Tractor unit','Trucks',58,2.6,'b83c2c',1.16),
 ('Scout car','Recon buggy','Military',84,7.2,'7d8458',1.1),
 ('MRAP','Armored assault truck','Military',64,4.5,'7a7b5c',1.08),
 ('Wheeled APC','Armored carrier','Military',62,5.2,'5e7a5f',1.06),
 ('Medium tank','Main battle tank','Military',42,4.6,'667b56',.94),
 ('Assault tank','Heavy tank','Military',30,2.9,'4b5a40',1.05),
 ('Mobile howitzer','Self-propelled artillery','Military',40,3.4,'707a52',1.02),
 ('Multiple rocket launcher','Rocket launcher truck','Military',50,3.6,'6b6f4a',1.06),
 ('Anti-tank missile jeep','Missile carrier','Military',70,5.6,'8a8c5a',.72),
 ('Self-propelled AA gun','Anti-aircraft gun truck','Military',46,3.9,'5f6b4c',1.08),
]
NUM=r'-?\d+(?:\.\d+)?'
def match_end(s,i):
    """s[i] is an opening bracket; return index after its match"""
    pairs={'[':']','{':'}','(':')'};stack=[];j=i;q=None
    while j<len(s):
        c=s[j]
        if q:
            if c=='\\':j+=2;continue
            if c==q:q=None
        elif c in '"\'`':q=c
        elif c in pairs:stack.append(pairs[c])
        elif c in ')]}':
            stack.pop()
            if not stack:return j+1
        j+=1
    raise ValueError
def value_end(s,i):
    """parse a JS value starting at i, until , or } or ] at depth 0"""
    j=i
    while j<len(s) and s[j] in ' \n':j+=1
    if s[j] in '[{(':return match_end(s,j)
    if s[j] in '"\'':
        q=s[j];j+=1
        while s[j]!=q:
            if s[j]=='\\':j+=1
            j+=1
        return j+1
    m=re.match(r'[^,}\]\n]+',s[j:]);return j+m.end()
def tweak(val,new,ctx_speed):
    name,base,group,top,pull,color,size=new
    v=val
    if ctx_speed and re.fullmatch(r'\[\s*'+NUM+r'\s*,\s*'+NUM+r'\s*\]',v.strip()):return '[%s,%s]'%(top,pull)
    v=re.sub(r'#[0-9a-fA-F]{6}','#'+color,v)
    v=re.sub(r'(["\'])[0-9a-fA-F]{6}\1',lambda m:m.group(1)+color+m.group(1),v)
    m=re.fullmatch(r'\[\s*('+NUM+r')\s*,\s*('+NUM+r')\s*,\s*('+NUM+r')\s*,\s*(["\'][a-z]+["\'])\s*\]',v.strip())
    if m:v='[%s,%s,%s,%s]'%(round(float(m.group(1))*size,2),round(float(m.group(2))*min(size,1.12),2),round(float(m.group(3))*min(size,1.1),2),m.group(4))
    return v
def clone(js,report=None):
    edits=[]
    speeds=[(m.start(),js.find(';',m.start())) for m in re.finditer(r'SPEEDS53\s*=\s*\{',js)]
    r41=[]
    for m in re.finditer(r'const road41=\[',js):r41.append((m.end()-1,match_end(js,m.end()-1)))
    tail={}
    for new in NEW:
        name,base=new[0],new[1]
        forms={base}
        if '×' in base:forms.add(base.replace('×','\\u00d7'))
        for form in forms:
            for q in '"\'':
                tok=q+form+q
                for m in re.finditer(re.escape(tok),js):
                    a,b=m.start(),m.end()
                    p=a-1
                    while p>=0 and js[p] in ' \n':p-=1
                    n=b
                    while n<len(js) and js[n] in ' \n':n+=1
                    if n>=len(js):continue
                    nm=q+(name if form==base else name.replace('×','\\u00d7'))+q
                    if js[n]==':' and js[p] in '{,':
                        e=value_end(js,n+1);val=js[n+1:e]
                        sp=any(s<a<t for s,t in speeds)
                        edits.append((e,','+nm+':'+tweak(val,new,sp),name,'key'))
                    elif js[p]=='[' and js[n]==',' and re.match(r'\s*'+NUM,js[n+1:]):
                        s0=p;e=match_end(js,s0);arr=js[s0:e].replace(tok,nm,1)
                        edits.append((e,','+arr,name,'record'))
                    elif js[p] in '[,' and js[n] in ',]':
                        box=[r for r in r41 if r[0]<a<r[1]]
                        if box:tail.setdefault(box[0],[]).append(nm)
                        else:edits.append((b,','+nm,name,'list'))
        if re.fullmatch(r'[A-Za-z_$][\w$]*',base):
            for m in re.finditer(r'(?<=[{,\s])'+re.escape(base)+r'\s*:',js):
                a=m.start();p=a-1
                while p>=0 and js[p] in ' \n':p-=1
                if js[p] not in '{,':continue
                e=value_end(js,m.end());val=js[m.end():e]
                sp=any(s<a<t for s,t in speeds)
                edits.append((e,",'"+name+"':"+tweak(val,new,sp),name,'bare'))
    for (s,e),names in tail.items():
        order=[q+n[0]+q for n in NEW for q in '"' ]
        names=sorted(set(names),key=lambda x:[n[0] for n in NEW].index(x[1:-1]))
        edits.append((e-1,','+','.join(names),'road41','tail'))
    if report is not None:report.extend(edits)
    for pos,txt,_,_ in sorted(edits,key=lambda x:-x[0]):js=js[:pos]+txt+js[pos:]
    return js
def options(page):
    label={'Everyday':'Cars · More','Performance':'Cars · More','Trucks':'Trucks','Military':'Military · More vehicles'}
    groups={}
    for new in NEW:groups.setdefault(label[new[2]],[]).append(new[0])
    html=''.join('<optgroup label="%s">%s</optgroup>'%(g,''.join('<option>%s</option>'%n for n in names)) for g,names in groups.items())
    k=page.find('<optgroup label="Two wheels">');assert k>0;e=page.find('</optgroup>',k)+len('</optgroup>')
    return page[:e]+html+page[e:]
