"""Local workspace records, queue ordering and immutable model checkpoints."""
from pathlib import Path
import hashlib,json,re,shutil,time,uuid

ID=re.compile(r'^[a-f0-9]{32}$')
def read(path, default=None):
    path = Path(path)
    if not path.is_file():
        return default
    for attempt in range(10):
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return default
        except PermissionError:
            # On Windows the old file can briefly be delete-pending during atomic replacement.
            if attempt == 9:
                raise
            time.sleep(.02)

def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    # A Windows reader can briefly hold the destination without delete sharing.
    for attempt in range(30):
        try:temp.replace(path);break
        except PermissionError:
            if attempt==29:raise
            time.sleep(.02)
def name(value,limit=80):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or any(ord(c)<32 for c in value):raise ValueError('Choose a name of 1–'+str(limit)+' characters.')
    return value.strip()

def finishing_source(folder, settings):
    linked_cache = settings.get('source_kind') in ('refinish', 'multiview_texture_refinement')
    identifier = settings.get('finish_source_id') if linked_cache else folder.name
    if not isinstance(identifier, str) or not ID.fullmatch(identifier):
        return None
    source = folder.parent / identifier
    cache = source / 'raw_state.pt'
    if source.resolve().parent == folder.parent and not cache.is_symlink() and cache.is_file():
        return identifier
    return None


class Workspace:
    def __init__(self,root):
        self.root=Path(root);self.path=self.root/'workspace.json';self.queue_path=self.root/'queue.json'
        self.data=read(self.path,dict(version=1,folders=[],views=[]))
        self.queue=read(self.queue_path,dict(version=1,paused=False,items=[]))
    def save(self):write(self.path,self.data)
    def save_queue(self):write(self.queue_path,self.queue)
    def folder(self,identifier):
        if identifier=='':return None
        result=next((f for f in self.data['folders'] if f['id']==identifier),None)
        if result is None:raise ValueError('Folder not found.')
        return result
    def save_folder(self,raw,identifier=None):
        title=name(raw.get('name'));parent=raw.get('parent_id','');self.folder(parent)
        if identifier:
            current=self.folder(identifier);cursor=parent
            while cursor:
                if cursor==identifier:raise ValueError('A folder cannot contain itself.')
                cursor=self.folder(cursor)['parent_id']
            current.update(name=title,parent_id=parent)
        else:
            if len(self.data['folders'])>=500:raise ValueError('Folder limit reached.')
            current=dict(id=uuid.uuid4().hex,name=title,parent_id=parent,created=time.time());self.data['folders'].append(current)
        self.save();return current
    def save_view(self,raw,identifier=None):
        value=dict(name=name(raw.get('name')),query=raw.get('query',''),filter=raw.get('filter','all'),folder_id=raw.get('folder_id','*'))
        if any(not isinstance(value[k],str) or len(value[k])>160 for k in ('query','filter','folder_id')):raise ValueError('Invalid saved view.')
        if value['folder_id']!='*':self.folder(value['folder_id'])
        if identifier:
            current=next((v for v in self.data['views'] if v['id']==identifier),None)
            if current is None:raise ValueError('Saved view not found.')
            current.update(value)
        else:
            if len(self.data['views'])>=100:raise ValueError('Saved view limit reached.')
            current=dict(id=uuid.uuid4().hex,**value);self.data['views'].append(current)
        self.save();return current
    def enqueue(self,identifier,priority=0,held=False):
        self.enqueue_many([identifier], priority, held)

    def enqueue_many(self, identifiers, priority=0, held=False):
        if type(priority) is not int or not -2<=priority<=2:raise ValueError('Priority must be between -2 and 2.')
        previous = self.queue['items']
        items = previous[-1000:] if len(previous) >= 2000 else previous.copy()
        items.extend(dict(id=identifier, priority=priority, held=held, created=time.time()) for identifier in identifiers)
        self.queue['items'] = items
        try:
            self.save_queue()
        except OSError:
            self.queue['items'] = previous
            raise
    def pending(self,identifier):return any(i['id']==identifier and not i.get('cancelled') for i in self.queue['items'])
    def ordered(self):return sorted(self.queue['items'],key=lambda i:(-i['priority'],i['created']))

SNAPSHOT_FILES=('model.glb','model.blend','settings.json','metadata.json','result.json','physics.json','lod-manifest.json','motion-report.json','presentation.json',
                'character.json','requad-edges.bin','requad-source.blend')
SNAPSHOT_DIRS=('LODs','Collisions','Presentation')
def snapshot_bytes(folder):
    folder=Path(folder)
    return (sum((folder/name).stat().st_size for name in SNAPSHOT_FILES if (folder/name).is_file())
            + sum(file.stat().st_size for name in SNAPSHOT_DIRS for file in (folder/name).rglob('*') if file.is_file()))

def checkpoint(folder,label,operation='checkpoint',*,identifier=None):
    folder=Path(folder)
    if not (folder/'model.glb').is_file():raise ValueError('This model has no completed geometry.')
    digest=hashlib.sha256((folder/'model.glb').read_bytes()).hexdigest();identifier=identifier or uuid.uuid4().hex
    if not ID.fullmatch(identifier):raise ValueError('Invalid checkpoint identifier.')
    target=folder/'Revisions'/identifier
    if target.exists():
        entry=read(target/'revision.json',{})
        if entry.get('sha256')!=digest:raise ValueError('The checkpoint no longer matches the original model.')
        return entry
    target.parent.mkdir(parents=True,exist_ok=True)
    staged=target.parent/('.checkpoint-'+uuid.uuid4().hex);staged.mkdir()
    try:
        for filename in SNAPSHOT_FILES:
            if (folder/filename).is_file():shutil.copy2(folder/filename,staged/filename)
        for dirname in SNAPSHOT_DIRS:
            if (folder/dirname).is_dir():shutil.copytree(folder/dirname,staged/dirname)
        entry=dict(id=identifier,label=name(label,100),operation=operation,created=time.time(),sha256=digest,bytes=sum(p.stat().st_size for p in staged.rglob('*') if p.is_file()))
        write(staged/'revision.json',entry);staged.rename(target);return entry
    finally:
        if staged.is_dir():shutil.rmtree(staged)
def revisions(folder):
    return sorted([read(p) for p in (Path(folder)/'Revisions').glob('*/revision.json')],key=lambda r:r['created'],reverse=True)
