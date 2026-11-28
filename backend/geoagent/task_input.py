"""Explicit answers to material GIS questions, with resumable checkpoints."""
from typing import Literal
from langgraph.types import interrupt
from pydantic import BaseModel, ConfigDict, Field
from .memory import digest
from .store import now


class TaskField(BaseModel):
    model_config=ConfigDict(extra='forbid')
    key:str=Field(pattern=r'^[a-z][a-z0-9_]{0,31}$')
    label:str=Field(min_length=1,max_length=100)
    kind:Literal['choice','layer','text']
    options:list[str]=Field(default_factory=list,max_length=20)
    suggested:str | None=Field(default=None,max_length=180)


def validate_answers(store,confirmation,values):
    fields=confirmation['fields']
    if set(values)!={item['key'] for item in fields}:
        raise ValueError('请填写卡片里的全部待确认项。')
    for item in fields:
        answer=values[item['key']].strip()
        if not answer or len(answer)>200:
            raise ValueError(item['label']+' 需要 1–200 个字符。')
        if item['kind']!='text' and answer not in {o['value'] for o in item['options']}:
            raise ValueError(item['label']+' 请选择卡片内的有效选项。')
        if item['kind']=='layer':store.get_layer(answer)
    return {key:value.strip() for key,value in values.items()}


def install(registry,Tool,Args):
    store=registry.store

    class Confirm(Args):
        objective:str=Field(min_length=1,max_length=300)
        fields:list[TaskField]=Field(min_length=1,max_length=5)

    def confirm(args,run_id):
        frame=getattr(registry._local,'frame',None)
        if not frame or store.run(run_id)['mode']!='model':
            raise ValueError('任务确认仅用于有检查点的模型任务。')
        if len({field.key for field in args.fields})!=len(args.fields):
            raise ValueError('任务确认字段不能重复。')
        id=digest([run_id,frame[0],args.model_dump()])[:32]
        try:pending=store.object('task_confirmations',id)
        except ValueError:
            fields=[]
            for field in args.fields:
                values=field.options
                if len(set(values))!=len(values) or any(not x or len(x)>180 or x!=x.strip() for x in values):
                    raise ValueError('确认选项必须是唯一、非空的简短值。')
                if (field.kind=='choice' and len(values)<2) or (field.kind=='layer' and not values) or (field.kind=='text' and values):
                    raise ValueError('choice 需要至少两个选项，layer 需要有效图层 ID，text 无需选项。')
                options=[{'value':v,'label':store.get_layer(v)['name'] if field.kind=='layer' else v} for v in values]
                if field.suggested and field.kind!='text' and field.suggested not in values:
                    raise ValueError('建议值必须来自候选项。')
                fields.append({**field.model_dump(),'options':options})
            pending={'id':id,'kind':'task_input','run_id':run_id,'step_id':frame[0],'objective':args.objective,
                     'fields':fields,'status':'pending','created_at':now()}
            store.put_object('task_confirmations',id,pending)
            store.event(run_id,'task_input_requested',pending)
        if pending['status']=='answered':return {'confirmed':pending['values']}
        decision=interrupt(pending)
        if decision.get('confirmation_id')!=id:raise ValueError('回答与当前任务卡片不对应。')
        values=validate_answers(store,pending,decision['values'])
        store.put_object('task_confirmations',id,{**pending,'status':'answered','values':values,'answered_at':now()})
        store.event(run_id,'task_input_answered',{'id':id,'values':values})
        return {'confirmed':values}

    registry.register(Tool('confirm_task',
        '仅当未确认的区域、输入图层、单位或统计方法会改变结论时使用。任务暂停并在侧栏让用户填写，然后同一任务继续。fields 的 kind=choice 使用实际选项，kind=layer 使用 list_layers 返回的图层 ID，kind=text 用于缺少的文字事实。suggested 只是建议；用户必须提交。简单明确的任务请直接执行。',
        Confirm,confirm))
