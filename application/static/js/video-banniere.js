document.querySelectorAll('[data-video-fond]').forEach(video=>{
  video.muted=true;
  video.loop=true;
  const play=()=>{if(video.paused && !document.hidden) video.play().catch(()=>{});};
  ['canplay','ended','pause'].forEach(name=>video.addEventListener(name,play));
  document.addEventListener('visibilitychange',play);
  window.addEventListener('pageshow',play);
  document.addEventListener('pointerdown',play,{passive:true});
  play();
});
