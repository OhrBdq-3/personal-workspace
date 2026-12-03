(() => {
  const en = document.documentElement.lang.startsWith('en');
  const tr = (zh, english) => en ? english : zh;
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  async function api(path, input) {
    const response = await fetch('api/model/' + path, {
      method: input ? 'POST' : 'GET',
      headers: {'X-Workspace-Client':'desktop-v1', 'Content-Type':'application/json'},
      body: input ? JSON.stringify(input) : undefined
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.error || 'HTTP ' + response.status);
    return result;
  }
  function button(text, fn, primary=false) {
    const b = el('button', text, 'btn' + (primary ? ' primary' : ''));
    b.type = 'button';
    b.onclick = async () => {
      b.disabled = true;
      try { await fn(); } catch (err) { toast(err.message); }
      finally { b.disabled = false; }
    };
    return b;
  }
  const switchGroup = el('section', undefined, 'pref-group');
  const switchPanel = el('div', undefined, 'pref-panel');
  const switchRow = el('div', undefined, 'pref-row');
  const label = el('label', tr('启用 AI 功能','Enable AI features'));
  label.htmlFor = 'enableAI';
  const toggle = el('button', undefined, 'switch');
  toggle.id = label.htmlFor;
  toggle.type = 'button';
  toggle.setAttribute('role','switch');
  switchRow.append(label,toggle);
  switchPanel.append(switchRow);
  switchGroup.append(switchPanel);
  document.querySelector('#page-settings .settings').prepend(switchGroup);

  let aiElements;
  function showAI(enabled) {
    if (enabled && !aiElements) aiElements = mountAI();
    for (const element of aiElements || []) element.style.display = enabled ? '' : 'none';
    toggle.classList.toggle('on',enabled);
    toggle.setAttribute('aria-checked',String(enabled));
  }
  toggle.onclick = () => {
    const enabled = toggle.getAttribute('aria-checked') !== 'true';
    try {
      desktopStorage.setItem('pw-ai-enabled',enabled ? '1' : '0');
      showAI(enabled);
    } catch (error) { toast(error.message); }
  };
  showAI(desktopPrefs['pw-ai-enabled'] === '1');

  function mountAI() {
    const group = el('section', undefined, 'pref-group');
    group.append(el('h2', tr('大模型接口','Model connection')));
    const panel = el('div', undefined, 'pref-panel');
    group.append(panel);
    switchGroup.after(group);
    function field(label, placeholder, type='text') {
      const row = el('label', undefined, 'pref-row');
      const input = el('input', undefined, 'field');
      input.type = type;
      input.autocomplete = 'off';
      input.placeholder = placeholder;
      input.style.width = '65%';
      row.append(el('strong',label),input);
      panel.append(row);
      return input;
    }
    const url = field(tr('接口地址','API endpoint'),'https://api.example.com/v1/chat/completions');
    const model = field(tr('模型名称','Model ID'),'model-id');
    const key = field('API Key',tr('选填，留空保留此地址已有密钥','Optional; leave blank to keep the saved key'),'password');
    const sessionRow = el('label',undefined,'pref-row');
    const session = el('input');
    session.type = 'checkbox';
    sessionRow.append(el('span',tr('仅本次使用密钥（可留空，跳过 Windows 凭据管理器）','Use a session-only key (optional; bypass Windows Credential Manager)')),session);
    panel.append(sessionRow);
    const footer = el('div',undefined,'pref-row');
    const status = el('small',tr('支持 OpenAI 兼容的 Chat Completions 接口','Supports OpenAI-compatible Chat Completions'));
    status.style.cssText = 'white-space:pre-wrap;overflow-wrap:anywhere;user-select:text';
    status.setAttribute('role','status');
    const actions = el('div');
    let configured = '';
    async function save(removeKey=false) {
      status.textContent = tr('正在保存…','Saving…');
      let result;
      try { result = await api('config',{url:url.value.trim(),model:model.value.trim(),key:key.value,sessionOnly:session.checked,removeKey}); } catch(e) { status.textContent = tr('保存失败：','Save failed: ') + e.message; throw e; }
      if (result.ok) {
        key.value = '';
        configured = url.value.trim();
        status.textContent = tr('已保存','Saved');
      }
    }
    actions.append(button(tr('清除密钥','Clear key'),async () => {
      if(confirm(tr('清除此接口地址的已存密钥？','Clear the saved key for this endpoint?'))) await save(true);
    }),button(tr('保存并测试','Save and test'),async () => {
      await save();
      status.textContent = tr('正在测试…','Testing…');
      try {await api('chat',{mode:'test',en}); status.textContent=tr('连接成功','Connected');}
      catch(e){status.textContent=tr('配置已保存，测试失败：','Saved; test failed: ')+e.message;}
    }),button(tr('保存接口','Save connection'),()=>save(),true));
    footer.append(status,actions); panel.append(footer);
    api('config').then(c=>{if(!url.value && !model.value){url.value=c.url;model.value=c.model;configured=c.url;}}).catch(e=>toast(e.message));

    const templateGroup = el('section', undefined, 'pref-group');
    const heading = el('h2', tr('周报模板','Weekly report template'));
    const templatePanel = el('div', undefined, 'pref-panel');
    const editor = el('textarea', undefined, 'field');
    editor.setAttribute('aria-label', heading.textContent);
    editor.rows = 7;
    editor.maxLength = 8000;
    editor.style.cssText = 'width:100%;resize:vertical';
    const templateActions = el('div', undefined, 'pref-row');
    const feedback = el('small','');
    feedback.setAttribute('role','status');
    let defaultFormat = '';
    const saveTemplate = button(tr('保存模板','Save template'), async () => {
      const custom = editor.value.trim();
      await api('template',{custom:custom === defaultFormat ? '' : custom});
      if (!custom) editor.value = defaultFormat;
      feedback.textContent = tr('已保存，下次生成周报时生效','Saved for the next weekly report');
    },true);
    const resetTemplate = button(tr('恢复默认','Restore default'), () => {
      editor.value = defaultFormat;
      feedback.textContent = tr('点击保存模板以应用','Save to apply');
    });
    editor.oninput = () => {feedback.textContent = tr('尚未保存','Unsaved changes');};
    templateActions.append(feedback,resetTemplate,saveTemplate);
    templatePanel.append(editor,templateActions);
    templateGroup.append(heading,templatePanel);
    group.after(templateGroup);
    editor.disabled = saveTemplate.disabled = resetTemplate.disabled = true;
    api('template').then(value => {
      defaultFormat = value.defaults[en ? 'en' : 'zh'];
      editor.value = value.custom || defaultFormat;
      editor.disabled = saveTemplate.disabled = resetTemplate.disabled = false;
    }).catch(err => {feedback.textContent = err.message;});

    function compose(mode) {
      if (!configured) {go('settings');url.focus();return;}
      const week = mode==='week';
      const title = week ? tr('生成周总结','Weekly summary') : tr('一句话建任务','Draft a task');
      const dialog = el('dialog',undefined,'card');
      dialog.style.cssText='width:min(620px,90vw);max-height:84vh;overflow:auto;color:var(--text);background:var(--bg);padding:24px;border:1px solid var(--line);border-radius:14px';
      document.body.append(dialog);
      const close=()=>dialog.close();
      dialog.onclose=()=>dialog.remove();
      const input=el('textarea',undefined,'field');
      input.rows=week?10:4; input.style.width='100%';
      const description=el('p',week ? tr('可编辑下方内容，仅将保留的文字发送至 ','Edit the text below. Only the remaining text is sent to ') + configured : tr('描述要做的事，生成后可编辑再保存。','Describe the task, then review and save the draft.'));
      dialog.append(el('h2',title),description,input);
      const sources=el('details');
      if(week){
        const today=new Date(), monday=new Date(today.getFullYear(),today.getMonth(),today.getDate()-(today.getDay()+6)%7);
        const date=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
        const rows=getWorkEntries().filter(x=>x.date>=date(monday)&&x.date<=date(today));
        const minutes=window.weeklyWorkMinutes(monday,today);
        input.value=[date(monday)+' — '+date(today),tr('累计工时（分钟）','Work minutes')+' '+minutes,...rows.map((x,i)=>'['+(i+1)+'] '+[x.date,x.title,x.status,x.progress].filter(Boolean).join(' · '))].join('\n');
        sources.append(el('summary',tr('查看原始记录','View source records')));
        rows.forEach((x,i)=>{
          const task=data.tasks.find(t=>String(t.id)===String(x.taskId));
          const label='['+(i+1)+'] '+x.date+' '+x.title;
          sources.append(task?button(label,()=>{close();openTask(task.id);}):el('p',label));
        });
        dialog.append(sources);
      }
      const controls=el('div',undefined,'pref-row');
      const message=el('small',''); message.setAttribute('role','status');
      const generate=button(tr('生成草稿','Generate draft'),async()=>{
        if(!input.value.trim()) {input.focus();return;}
        message.textContent=tr('正在生成…','Generating…');
        try {
          const {text}=await api('chat',{mode,text:input.value,en});
          if(!dialog.open)return;
          if(week){
            input.value=text; description.textContent=tr('周总结草稿，可编辑后复制。','Edit the summary before copying.');
            generate.replaceWith(button(tr('复制草稿','Copy draft'),async()=>{
              input.select();
              if(!document.execCommand('copy')) throw Error(tr('请按 Ctrl+C 复制','Press Ctrl+C to copy'));
              toast(tr('已复制','Copied'));
            },true));
          }else{
            const draft=JSON.parse(text.replace(/^\x60{3}(?:json)?\s*/i,'').replace(/\s*\x60{3}$/,''));
            if(typeof draft.title!=='string'||!draft.title.trim())throw Error(tr('模型未返回事项名称','Missing task title'));
            close();openTask();
            document.getElementById('fTitle').value=draft.title;
            document.getElementById('fProgress').value=typeof draft.notes==='string'?draft.notes:'';
          }
          message.textContent='';
        }catch(e){message.textContent=e.message;}
      },true);
      controls.append(message,button(tr('关闭','Close'),close),generate);
      dialog.append(controls);dialog.showModal();input.focus();
    }
    const weekly = button(tr('生成周总结','Weekly summary'),()=>compose('week'));
    const task = button(tr('一句话建任务','Draft a task'),()=>compose('task'));
    document.querySelector('#page-logs .heading').append(weekly);
    document.querySelector('#page-tasks .toolbar').append(task);
    return [group, templateGroup, weekly, task];
  }
})();