"""Deterministic GIS/artifact acceptance, independent of the model's final prose."""
import math
import hashlib
from .memory import Memory,digest


def export_format(value):
    if not value:return None
    value=value.lower().lstrip('.')
    return {'jpg':'jpeg','geotiff':'tif'}.get(value,value)


def artifact_proof(store,item):
    relative=item.get('path')
    path=(store.root/relative).resolve() if relative else None
    passed=bool(path and path.is_relative_to(store.root.resolve()) and path.is_file() and path.stat().st_size)
    checksum=None
    if passed:
        with path.open('rb') as stream:checksum=hashlib.file_digest(stream,'sha256').hexdigest()
    passed=passed and item.get('sha256',checksum)==checksum
    return {'id':item.get('id'),'format':export_format(item.get('format')),'passed':passed,'path':relative,'sha256':checksum}


def result_layers(data):
    if not isinstance(data,dict):return []
    ids=[data['layer_id']] if data.get('layer_id') else []
    ids.extend(x['layer_id'] for x in data.get('layers',[]) if isinstance(x,dict) and x.get('layer_id'))
    return list(dict.fromkeys(ids))


def check_layer(store,id,requirements=None):
    from pyproj import CRS
    requirements=requirements or {};errors=[];warnings=[]
    layer=store.get_layer(id)
    warnings.extend(layer.get('import_warnings',[]))
    content_hash,_=Memory(store).fingerprint(id)
    if layer.get('kind')=='raster':
        import rasterio
        from .formats import raster_path
        with rasterio.open(raster_path(store,id)) as src:
            if not src.crs or src.width<=0 or src.height<=0:errors.append('栅格缺少 CRS 或有效尺寸')
            if src.width*src.height!=layer.get('count'):errors.append('栅格尺寸与目录不一致')
    else:
        from shapely.geometry import shape
        data=store.data(id);features=data['features']
        if len(features)!=layer['count']:errors.append('要素数量与目录不一致')
        for f in features:
            g=shape(f['geometry'])
            if not g.is_valid or g.is_empty:errors.append('包含无效或空几何');break
            if not all(math.isfinite(x) for x in g.bounds):errors.append('几何范围包含非有限数值');break
        if requirements.get('geometry_type') and requirements['geometry_type'] not in layer['geometry_types']:errors.append('几何类型不符合验收条件')
    from .formats import data_crs
    native=data_crs(store,layer)
    if CRS(layer.get('provenance',{}).get('native_crs') or layer['crs'])!=native:
        warnings.append('目录声明与实际分析文件 CRS 不一致。验收依据实际文件；如需原投影请重新导入。')
    if requirements.get('crs') and native!=CRS(requirements['crs']):errors.append('成果 CRS 不符合验收条件')
    if not set(requirements.get('fields',[]))<=set(layer.get('fields',[])):errors.append('缺少要求的输出字段')
    if 'min_count' in requirements and layer['count']<requirements['min_count']:errors.append('成果数量小于验收要求')
    if requirements.get('max_count') is not None and layer['count']>requirements['max_count']:errors.append('成果数量超过验收要求')
    if layer['count']==0:warnings.append('结果为空，请确认空间范围和筛选条件')
    return {'layer_id':id,'passed':not errors,'errors':errors,'warnings':warnings,'content_hash':content_hash,
            'checks':['file_exists','crs','geometry_or_dimensions','count','declared_requirements']}


def validate_result(store,name,data,requirements=None):
    if not isinstance(data,dict):return {'passed':True,'layers':[],'artifacts':[],'errors':[],'warnings':[]}
    if name=='remove_layer':
        id=data.get('removed_id');errors=[]
        if not id or any(x['id']==id for x in store.layers()):errors.append('图层仍在工作区中，删除未完成')
        try:
            store.object('removed_layers',id)
        except ValueError:errors.append('删除记录不存在')
        return {'passed':not errors,'layers':[],'artifacts':[],'errors':errors,'warnings':[],'checks':['absent_from_workspace','recovery_metadata_retained']}
    layers=[];errors=[];warnings=[];artifacts=[]
    if requirements and any(requirements.get(k) for k in ('fields','crs','geometry_type','min_count')) and not result_layers(data):
        errors.append('验收条件要求空间图层，但工具未发布图层')
    for id in result_layers(data):
        try:report=check_layer(store,id,requirements)
        except Exception as exc:report={'layer_id':id,'passed':False,'errors':[str(exc)],'warnings':[]}
        layers.append(report);errors.extend(report['errors']);warnings.extend(report['warnings'])
    candidates=list(data.get('artifacts',[]))
    if data.get('path') and data.get('url'):candidates.append(data)
    for item in candidates:
        if not item.get('path'):continue
        proof=artifact_proof(store,item)
        artifacts.append(proof)
        if not proof['passed']:errors.append('导出成果不存在、为空或位于工作区外')
    inherited=data.get('validation',{})
    if isinstance(inherited,dict):
        for key,value in inherited.items():
            if value is False:
                if key=='nonempty':warnings.append('图层为空，请确认筛选条件')
                else:errors.append('工具后置校验失败：'+key)
    if name=='execute_code' and not layers and not candidates and not data.get('scalars'):
        errors.append('代码没有发布图层、文件或统计结果')
    from .quality import merge_report
    return merge_report({'passed':not errors,'layers':layers,'artifacts':artifacts,'errors':errors,'warnings':warnings,
            'scope':'结构、空间数据有效性、文件完整性、声明的验收条件及适用的独立核验'},data)


def attempt_key(step):
    result=step.get('result',{})
    data=result.get('data')
    preflight=data.get('quality',{}).get('preflight',{}) if isinstance(data,dict) else result.get('quality',{})
    return digest([step['name'],step.get('signature',step.get('arguments',{})),
                   step.get('input_hashes',{}),preflight.get('declarations',{})])


def validate_run(store,run):
    errors=[];warnings=[];layers=[];unresolved={};proofs={};layer_proofs={};publishers={};primary_outputs=[]
    plan=store.setting('plan:'+run['id'],{})
    steps=store.steps(run['id'])
    receipts={x['id']:x for x in steps if x.get('status')=='completed'}
    plan_index={};resolved=set()
    for index,item in enumerate(plan.get('steps',[])):
        evidence=item.get('evidence',[])
        if item.get('status')!='completed' or not evidence or any(not receipts.get(id,{}).get('result',{}).get('success') for id in evidence):
            errors.append('计划步骤尚未完成或缺少有效执行证据：'+item['title'])
            continue
        if item.get('tool') and not any(receipts[id]['name']==item['tool'] for id in evidence):
            errors.append('计划步骤没有匹配的工具证据：'+item['title'])
        for id in evidence:
            if id in plan_index:errors.append('同一执行证据被用于多个计划步骤。')
            plan_index[id]=index
        resolved.update(item.get('supersedes',[]))
    for id,step in receipts.items():
        result=step['result']
        warnings.extend(result.get('validation',{}).get('warnings',[]))
        key=attempt_key(step)
        proofs.update({p['id']:(id,p,result.get('success',False)) for p in result.get('validation',{}).get('artifacts',[])
                       if p.get('id') and p['passed']})
        if result.get('success'):
            for earlier in unresolved.get(key,[]):
                if earlier not in plan_index or plan_index.get(earlier)==plan_index.get(id):resolved.add(earlier)
            ids=result_layers(result.get('data'))
            if ids:primary_outputs.append(ids[0])
            for layer_id in ids:publishers.setdefault(layer_id,id)
            for proof in result.get('validation',{}).get('layers',[]):
                if proof.get('passed') and proof.get('content_hash'):layer_proofs.setdefault(proof['layer_id'],proof['content_hash'])
        else:
            unresolved.setdefault(key,[]).append(id)
    candidates=[x for x in store.objects('exports') if x.get('run_id')==run['id']]
    exports=[x for x in candidates if not x.get('superseded_by')]
    superseded={x['id'] for x in candidates if x.get('superseded_by')}
    for ids in unresolved.values():
        for id in ids:
            step=receipts[id];data=step['result'].get('data')
            map_replaced=step['name']=='export_map' and isinstance(data,dict) and data.get('id') in superseded
            if id not in resolved and not map_replaced:errors.append(step['result'].get('error','工具执行失败'))
    repaired_reports=set()
    for id in resolved:
        data=receipts.get(id,{}).get('result',{}).get('data')
        if isinstance(data,dict) and data.get('quality',{}).get('report_id'):
            repaired_reports.add(data['quality']['report_id'])
    requirements=store.setting('acceptance:'+run['id'],run.get('acceptance',{}))
    published=[x for x in store.layers() if x.get('provenance',{}).get('run_id')==run['id']]
    current={x['id'] for x in published}
    primary=next((id for item in exports if item.get('map_review_id') for id in item.get('map_layer_ids',[]) if id in current),None)
    if primary is None:primary=next((id for id in reversed(primary_outputs) if id in current),published[-1]['id'] if published else None)
    layer_requirement=requirements.get('layer',{})
    for layer in published:
        try:report=check_layer(store,layer['id'],layer_requirement if layer['id']==primary else {})
        except Exception as exc:report={'passed':False,'layer_id':layer['id'],'errors':[str(exc)],'warnings':[]}
        if layer['id'] in layer_proofs and layer_proofs[layer['id']]!=report.get('content_hash'):
            report['passed']=False;report['errors'].append('成果图层与执行回执版本不一致：'+layer['name'])
        layers.append(report);errors.extend(report['errors']);warnings.extend(report['warnings'])
    requires_layer=(requirements.get('require_layer') or any(layer_requirement.get(k) for k in ('fields','crs','geometry_type','min_count'))
                    or layer_requirement.get('max_count') is not None)
    if requires_layer and primary not in layer_proofs:
        errors.append('任务要求生成图层，但没有可核对的发布回执。')
    files=[]
    for item in exports:
        proof=artifact_proof(store,item)
        if not proof['passed']:
            errors.append('导出文件丢失或为空：'+item.get('name',''));continue
        receipt=proofs.get(item['id'])
        if receipt and proof!=receipt[1]:
            errors.append('导出文件与执行回执版本不一致：'+item.get('name',''));continue
        if receipt:
            files.append({k:item.get(k) for k in ('id','name','url','format','role','map_review_id','preview_url','project_id',
                                                'based_on_export_id','source_layer_id','parent_export_id','batch_id')} |
                         {'step_id':receipt[0],'sha256':proof['sha256'],'accepted':receipt[2]})
    formats={export_format(item['format']) for item in files if item['accepted'] and
             (not requirements.get('require_layer') or not item['source_layer_id'] or item['source_layer_id']==primary)}
    for fmt in requirements.get('formats',[]):
        if export_format(fmt) not in formats:errors.append('缺少要求的导出格式：'+fmt)
    quality=[];unverified=[];seen=set()
    for item in store.objects('quality_reports'):
        if item.get('run_id')!=run['id'] or item['id'] in repaired_reports:continue
        domain=item['domain'];key=(item['preflight']['fingerprint'],domain.get('output_layer_id'))
        if key in seen:continue
        seen.add(key);quality.append(item)
        if domain.get('output_layer_id') and domain.get('output_hash'):
            try:
                if Memory(store).fingerprint(domain['output_layer_id'])[0]!=domain['output_hash']:errors.append('成果文件发生变化，独立核验报告已失效。')
            except Exception as exc:errors.append(str(exc))
        errors.extend(domain.get('errors',[]));warnings.extend(item['preflight'].get('warnings',[])+domain.get('warnings',[]))
        unverified.extend(item['preflight'].get('unverified',[])+domain.get('unverified',[]))
    code_outputs=set()
    for step in steps:
        if step.get('name')=='execute_code' and step.get('result',{}).get('success'):
            code_outputs.update(result_layers(step['result'].get('data',{})))
    verified={q['domain'].get('output_layer_id') for q in quality if q['domain'].get('passed') and q['domain'].get('coverage')=='complete_within_scope'}
    if code_outputs-verified:
        message='自定义代码成果尚无完整的独立领域核验：'+', '.join(sorted(code_outputs-verified))
        unverified.append(message)
        if (run.get('analysis_context') or {}).get('verification')=='strict':errors.append(message)
    maps=[]
    for item in exports:
        if not item.get('map_review_id'):continue
        review=store.object('map_reviews',item['map_review_id']);maps.append({'review_id':review['id'],'preview_url':review['preview_url'],**review['report']})
        errors.extend(review['report']['errors']);warnings.extend(review['report']['warnings']);unverified.extend(review['report']['unverified'])
        if run.get('mode')=='model' and run.get('vision_enabled',True) and review['visual_review']['status']!='pass':
            errors.append('导出地图尚未通过视觉审阅，请 inspect_map(export_id='+item['id']+') 后记录观察或修改重出图。')
    failed_layers={x['domain'].get('output_layer_id') for x in quality if not x['domain']['passed']}
    delivery={'layer_id':primary,'layer_ids':[x['layer_id'] for x in layers if x['passed'] and x['layer_id'] not in failed_layers],
              'layer_steps':{id:step for id,step in publishers.items() if id in current},'files':files}
    return {'passed':not errors,'errors':list(dict.fromkeys(errors)),'warnings':list(dict.fromkeys(warnings)),
            'unverified':list(dict.fromkeys(unverified)),'quality_reports':quality,'map_reviews':maps,
            'layers':layers,'artifact_count':len(files),'requirements':requirements,'delivery':delivery,
            'report_url':f"/api/runs/{run['id']}/quality"}
