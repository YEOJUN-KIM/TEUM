/* Theme: light is the default; the explicit choice is stored locally. Loaded synchronously in <head> to avoid a flash. */
(function(){
  var KEY='tum-theme',root=document.documentElement;
  function stored(){try{var v=localStorage.getItem(KEY);return v==='dark'||v==='light'?v:null;}catch(e){return null;}}
  function apply(t){root.setAttribute('data-theme',t);var b=document.getElementById('theme-toggle');if(b){b.setAttribute('aria-pressed',t==='dark'?'true':'false');b.title=t==='dark'?'라이트 모드로 전환':'다크 모드로 전환';}}
  apply(stored()||'light');
  document.addEventListener('DOMContentLoaded',function(){
    var b=document.getElementById('theme-toggle');if(!b)return;
    apply(root.getAttribute('data-theme')||'light');
    b.addEventListener('click',function(){var n=root.getAttribute('data-theme')==='dark'?'light':'dark';apply(n);try{localStorage.setItem(KEY,n);}catch(e){}});
  });
})();
