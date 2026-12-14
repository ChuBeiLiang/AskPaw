const TOKEN = "s0Re46XjMA65BIegTUYtaRYba7Bmyy3y70RcsqHCnP0";
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => chrome.contextMenus.create({
    id: 'askpaw', title: 'AskGPT · 用学习小爪提问', contexts: ['selection']
  }));
});
chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if(info.menuItemId !== 'askpaw') return;
  try {
    const res = await fetch('http://127.0.0.1:17641/selection', {
      method:'POST', headers:{'Content-Type':'application/json','X-AskPaw-Token':TOKEN},
      body: JSON.stringify({text:info.selectionText, source:info.pageUrl || '',title:tab?.title || ''}),
      signal:AbortSignal.timeout(5000)
    });
    if(!res.ok) throw new Error('connection');
  } catch(e) {
    chrome.notifications.create({type:'basic',iconUrl:'icon.png',title:'AskPaw 尚未连接',
      message:'请先启动学习小爪。若已经启动，请从设置重新导出并重新加载插件。'});
  }
});
