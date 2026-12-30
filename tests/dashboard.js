const fs=require('node:fs'), assert=require('node:assert/strict'),vm=require('node:vm')
const html=fs.readFileSync('docs/index.html','utf8'), elements={}
const ctx={document:{getElementById:id=>elements[id]??={value:'',scrollIntoView(){},showModal(){}}},assert,
 snapshot:JSON.parse(fs.readFileSync(process.argv[2]||'docs/latest.json','utf8'))}
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0].split('\nboot();')[0]+
`
localView=true;init(snapshot)
assert.equal(rows.length,snapshot.rows.length)
for(const [term,name] of [['生猪','生猪养殖'],['粮食种子','种子'],['中药材','中药'],['PVC','氯碱']]){
 $('query').value=term;$('query').oninput()
 assert.ok(visible.some(x=>x.name.includes(name)),term)
}
$('save').onclick();$('star').onclick();assert.equal(visible.length,1)
reset()
if(data.desk){
 assert.ok(($('home').innerHTML.match(/data-go=/g)||[]).length<=3)
 for(chosen of rows){
  detail()
  assert.ok($('detail').innerHTML.includes('压力测试'))
  assert.ok(!$('detail').innerHTML.includes('NaN'))
 }
}
$('query').value='不存在的查询';$('query').oninput();assert.equal(visible.length,0)
$('audit').onclick();assert.ok($('report').innerHTML.includes('Brier'))
`,ctx)
