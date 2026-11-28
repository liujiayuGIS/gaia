import json
import os
import threading
import time
import zipfile

import geopandas as gpd
import pytest
from fastapi.testclient import TestClient
from shapely.geometry import LineString

from geoagent import cartography, durable, formats
from geoagent.app import create_app
from geoagent.harness import Registry, execute_run
from geoagent.memory import Memory
from geoagent.spatial_contracts import preflight
from geoagent.store import Store
from geoagent.validation import validate_run


def test_projected_csv_keeps_the_real_native_coordinates(tmp_path,monkeypatch):
    store=Store(tmp_path)
    asset=formats.stage_files(store,[('站点.csv',b'name,x,y\nA,550000,5180000\n')])
    layer=formats.import_asset(store,asset['id'],source_crs='EPSG:32610')
    saved=gpd.read_file(formats.vector_path(store,layer['id']),engine='pyogrio')
    assert (saved.geometry.x.iloc[0],saved.geometry.y.iloc[0])==(550000,5180000)
    assert formats.data_crs(store,layer).to_epsg()==32610
    assert -180<store.data(layer['id'])['features'][0]['geometry']['coordinates'][0]<180

    # A beta.5 workspace may have a WGS84 file and a projected native_crs in its catalog.
    legacy=store.add_layer('旧站点',store.data(layer['id']),provenance={'native_crs':'EPSG:32610'})
    monkeypatch.setattr('geoagent.algorithms.get_spec',lambda id:{'parameters':{
        'INPUT':{'type':'layer'},'DISTANCE':{'type':'number','default':10}}})
    checks=preflight(store,'qgis:native:buffer',{'INPUT':legacy['id'],'DISTANCE':1},{'distance_unit':'m'})
    assert not checks['passed'] and checks['input_crs'][legacy['id']]=='EPSG:4326'
    assert any(item['code']=='input_crs' and item['status']=='warning' for item in checks['checks'])


def test_delivery_uses_file_receipts_and_requires_planned_steps(tmp_path):
    from geoagent.execution import scope
    store=Store(tmp_path)
    layer=formats.add_frame(store,'道路',gpd.GeoDataFrame({'name':['A']},
        geometry=[LineString([(550000,5180000),(550500,5180200)])],crs=32610),{})
    run={'id':'export','mode':'offline','status':'running','acceptance':{'formats':['gpkg','csv']}}
    store.save_run(run)
    registry=Registry(store)
    with scope(registry,'qa'):
        plan=registry.execute(run['id'],'update_task_plan',{'steps':[{'title':'导出数据','tool':'export_data'}]},threading.Event())
        gpkg=registry.execute(run['id'],'export_data',{'layer_id':layer['id'],'format':'gpkg'},threading.Event())
        csv=registry.execute(run['id'],'export_data',{'layer_id':layer['id'],'format':'csv'},threading.Event())
        assert plan['success'] and gpkg['success'] and csv['success']
        assert '计划步骤' in ' '.join(validate_run(store,run)['errors'])
        assert registry.execute(run['id'],'update_task_step',{
            'index':0,'status':'completed','evidence':[gpkg['step_id'],csv['step_id']]},threading.Event())['success']
    accepted=validate_run(store,run)
    assert accepted['passed'],accepted['errors']
    assert {item['format'] for item in accepted['delivery']['files']}=={'gpkg','csv'}
    (store.root/gpkg['data']['path']).write_bytes(b'replaced')
    assert '版本不一致' in ' '.join(validate_run(store,run)['errors'])


def test_different_input_success_cannot_clear_a_failure(tmp_path):
    store=Store(tmp_path);run={'id':'r','mode':'model'}
    def receipt(id,layer,passed):
        store.save_step('r',id,{'name':'run_algorithm','status':'completed',
            'arguments':{'algorithm_id':'clip','arguments':{'layer_id':layer}},'input_hashes':{layer:layer+'hash'},
            'result':{'success':passed,'error':'输入 A 失败'}})
    receipt('a','a',False);receipt('b','b',True)
    assert '输入 A 失败' in validate_run(store,run)['errors']
    receipt('a_retry','a',True)
    assert validate_run(store,run)['passed']


def test_confirmation_resumes_same_run_and_checks_answers(tmp_path,monkeypatch):
    monkeypatch.setenv('GEOAGENT_DISABLE_QGIS','1')
    app=create_app(tmp_path)
    fields=[{'key':'method','label':'距离口径','kind':'choice','options':['直线距离','步行路网']}]
    calls=[]
    def respond(client,config,payload):
        calls.append(payload)
        if len(calls)==1:
            return {'output':[{'type':'function_call','name':'confirm_task','call_id':'question',
                'arguments':json.dumps({'objective':'选择覆盖方法','fields':fields},ensure_ascii=False)}]}
        assert '步行路网' in payload['input'][-1]['output']
        return {'output':[{'type':'message','content':[{'type':'output_text','text':'已确认步行口径。'}]}]}
    monkeypatch.setattr(durable,'request_responses',respond)
    def settle(client,id):
        for _ in range(160):
            run=client.get('/api/runs/'+id).json()
            if run['status'] not in ('queued','running'):return run
            time.sleep(.025)
        pytest.fail('任务未在测试预算内结束。')
    with TestClient(app) as client:
        started=client.post('/api/runs',json={'session_id':'s','message':'计算公园覆盖',
            'mode':'model','base_url':'https://example.test/v1','model':'test','protocol':'responses','api_key':'test-key'})
        id=started.json()['id'];paused=settle(client,id)
        assert paused['status']=='waiting_input',paused
        url=f'/api/runs/{id}/resume';confirmation_id=paused['pending_confirmation']['id']
        assert client.post(url,json={'confirmation_id':confirmation_id,'values':{'method':'其他'}}).status_code==400
        result=client.post(url,json={'confirmation_id':confirmation_id,'values':{'method':'步行路网'}})
        assert result.status_code==202,result.text
        done=settle(client,id)
        assert done['id']==id and done['status']=='completed',done
        assert len(calls)==2
        assert len([e for e in done['events'] if e['type']=='task_input_answered'])==1


def test_pdf_readback_uses_captured_layout_even_if_current_draft_changes(tmp_path,monkeypatch):
    store=Store(tmp_path)
    layer=formats.add_frame(store,'道路',gpd.GeoDataFrame({'name':['A']},
        geometry=[LineString([(550000,5180000),(550500,5180200)])],crs=32610),{})
    cartography.update_layout(store,{'plugin_id':'python','output_profile':'paper-single',
                                     'title':'Original sheet','source_note':'Data source'})
    render=cartography.render_map
    def switch_draft(*args,**kwargs):
        content=render(*args,**kwargs)
        cartography.update_layout(store,{'title':'Concurrent edit'})
        return content
    monkeypatch.setattr(cartography,'render_map',switch_draft)
    item=cartography.export_map(store)
    audit=store.object('map_reviews',item['map_review_id'])
    assert item['name']=='Original sheet.pdf' and audit['layout_hash']==item['layout_hash']
    assert item['map_layer_ids']==[layer['id']] and item['dpi']==300
    assert audit['evidence']['preview_source']=='artifact'
    assert audit['evidence']['artifact_sha256']==item['sha256']
    assert audit['evidence']['artifact_page_mm']==pytest.approx([85,105],abs=.4)
    assert audit['evidence']['artifact_text'][0]['found']
    assert cartography.get_layout(store)['title']=='Concurrent edit'
    display=store.root/'layers'/(layer['id']+'.geojson')
    display.write_bytes(display.read_bytes()+b'\n')
    with pytest.raises(ValueError,match='数据版本已变化'):
        cartography.export_map(store,changes={'output_profile':'slides'},base_export_id=item['id'])


@pytest.mark.skipif(os.environ.get('GEOAGENT_NATIVE_TESTS')!='1',reason='Native QGIS integration')
def test_native_paper_and_slide_reuse_the_same_categorized_layer(tmp_path,monkeypatch):
    monkeypatch.delenv('GEOAGENT_DISABLE_QGIS',raising=False)
    store=Store(tmp_path)
    roads=formats.add_frame(store,'道路等级',gpd.GeoDataFrame({'等级':['主干道','次干道']},
        geometry=[LineString([(550000,5180000),(550500,5180200)]),LineString([(550100,5179900),(550350,5180300)])],crs=32610),{})
    store.style_layer(roads['id'],field='等级')
    cartography.update_layout(store,{'plugin_id':'qgis','focus_layer_id':roads['id'],'title':'道路分布图','source_note':'来源：教学样例'})
    first={'id':'paper','session_id':'s','mode':'offline','message_input':'把当前图层做成论文单栏图，导出 PDF',
           'acceptance':{'formats':['pdf','qgz']},'selected_layers':[roads['id']]}
    execute_run(store,Registry(store),first,None,threading.Event())
    done=store.run('paper')
    assert done['status']=='completed',done.get('message')
    paper=next(item for item in done['validation']['delivery']['files'] if item['role']=='map')
    paper=store.object('exports',paper['id'])
    review=store.object('map_reviews',paper['map_review_id'])
    assert review['evidence']['preview_source']=='artifact'
    assert review['evidence']['artifact_page_mm']==pytest.approx([85,105],abs=.4)
    assert any(item['expected']=='道路分布图' and item['found'] for item in review['evidence']['artifact_text'])
    bundle=next(item for item in paper['artifacts'] if item['format']=='zip')
    with zipfile.ZipFile(store.root/bundle['path']) as archive:
        assert 'project.qgz' in archive.namelist()
        assert 'data/'+roads['id']+'.gpkg' in archive.namelist()
    before=Memory(store).fingerprint(roads['id'])[0]
    second={'id':'slides','session_id':'s','mode':'offline','message_input':'把刚才那张图的图例移到右下，再另存一张 16:9 汇报版'}
    execute_run(store,Registry(store),second,None,threading.Event())
    done=store.run('slides')
    assert done['status']=='completed',done.get('message')
    exported=next(item for item in done['validation']['delivery']['files'] if item['role']=='map')
    slides=store.object('exports',exported['id'])
    assert slides['id']!=paper['id'] and slides['based_on_export_id']==paper['id']
    assert slides['layout']['legend_position']=='bottom-right' and slides['layout']['output_profile']=='slides'
    assert slides['layer_versions']==paper['layer_versions']=={roads['id']:before}
    assert not any(s['name']=='run_algorithm' for s in store.steps('slides'))
    assert cartography.get_layout(store)['output_profile']=='paper-single'

    from PIL import Image
    batch={'id':'multi','session_id':'s','mode':'offline','message_input':'同一张图导出 PNG、JPG、TIFF 和 SVG，100 DPI',
           'acceptance':{'formats':['png','jpeg','tiff','svg']}}
    execute_run(store,Registry(store),batch,None,threading.Event())
    done=store.run('multi')
    assert done['status']=='completed',done.get('message')
    items=done['validation']['delivery']['files']
    assert {item['format'] for item in items if item['role']=='map'}=={'png','jpeg','tiff','svg'}
    exports=[store.object('exports',item['id']) for item in items if item['role']=='map']
    assert len({item['project_id'] for item in exports})==1
    assert {item['layout_hash'] for item in exports}=={slides['layout_hash']}
    assert all(item['layer_versions']=={roads['id']:before} for item in exports)
    for item in exports:
        if item['format']=='svg':assert '<svg' in (store.root/item['path']).read_text()
        else:
            with Image.open(store.root/item['path']) as image:assert image.format==item['format'].upper()
    bundle=store.object('exports',next(item['id'] for item in items if item['role']=='map_bundle'))
    with zipfile.ZipFile(store.root/bundle['path']) as archive:
        assert set(archive.namelist())=={'map.png','map.jpg','map.tiff','map.svg'}
        assert archive.testzip() is None


@pytest.mark.skipif(os.environ.get('GEOAGENT_NATIVE_TESTS')!='1',reason='Native QGIS integration')
def test_native_comparison_has_matching_extent_and_fixed_breaks(tmp_path,monkeypatch):
    from shapely.geometry import box
    monkeypatch.delenv('GEOAGENT_DISABLE_QGIS',raising=False)
    store=Store(tmp_path)
    layers=[]
    for title,shift,values in [('一期',0,[8,21]),('二期',180,[16,39])]:
        frame=gpd.GeoDataFrame({'value':values},geometry=[
            box(550000+shift,5180000,550500+shift,5180400),
            box(550520+shift,5180000,550900+shift,5180400)],crs=32610)
        layer=formats.add_frame(store,title,frame,{})
        store.style_layer(layer['id'],field='value')
        layers.append(layer['id'])
    cartography.update_layout(store,{'plugin_id':'qgis','output_profile':'paper-double',
        'focus_layer_id':layers[0],'comparison_layer_id':layers[1],'class_breaks':[0,10,20,50],
        'title':'分期对照','summary_text':'面积统计口径一致'})
    item=cartography.export_map(store,'pdf',150)
    audit=store.object('map_reviews',item['map_review_id'])
    maps=[e for e in audit['evidence']['elements'] if e['kind']=='map']
    assert {e['id'] for e in maps}=={'main_map','comparison_map'}
    assert maps[0]['crs']==maps[1]['crs']=='EPSG:32610'
    assert maps[0]['scale']==pytest.approx(maps[1]['scale'])
    assert set(item['layer_versions'])==set(layers)
    assert any(e['element']=='summary' and e['found'] for e in audit['evidence']['artifact_text'])
