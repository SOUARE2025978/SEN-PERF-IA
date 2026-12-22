/* Graphiques locaux. Les comparaisons gardent les mêmes intervalles et la même unité. */
(() => {
  'use strict';
  const root=document.documentElement, el=id=>document.getElementById(id);
  const json=id=>JSON.parse(el(id).textContent);
  const css=name=>getComputedStyle(root).getPropertyValue('--'+name).trim();
  const tones=()=>['jade','azure','orchid','copper','cyan','berry','olive','iris','slate'].map(k=>css('viz-'+k));
  const fmt=new Intl.NumberFormat('fr-FR',{maximumFractionDigits:0});
  const amount=n=>fmt.format(n)+' F CFA';
  const percent=n=>n.toFixed(1).replace('.',',')+' %';
  const day=s=>(s||'').slice(0,10).split('-').reverse().join('/');
  const rgba=(hex,alpha)=>'rgba('+hex.slice(1).match(/../g).map(x=>parseInt(x,16)).join(',')+','+alpha+')';
  const add=(p,tag,t,c)=>{const e=document.createElement(tag);if(c)e.className=c;e.textContent=t;p.append(e);return e};
  function note(id,txt){if(el(id))el(id).textContent=txt}
  function legend(id,items){
    const box=el(id);if(!box)return;
    box.replaceChildren();
    items.forEach(([label,color,shape])=>{
      const item=add(box,'span',label,shape||'');
      item.style.setProperty('--swatch',color);
    });
  }
  const watchers=new WeakMap();
  function draw(id,traces,config={}){
    const node=el(id);
    if(!node||!window.Plotly)return;
    const small=node.clientWidth<450;
    const axis={automargin:true,zeroline:false,fixedrange:true,color:css('muted'),tickfont:{size:small?10:11}};
    const layout={
      autosize:true,paper_bgcolor:'transparent',plot_bgcolor:'transparent',separators:', ',
      font:{size:12,color:css('ink'),family:getComputedStyle(node).fontFamily},
      hoverlabel:{bgcolor:css('card'),bordercolor:css('line'),font:{color:css('ink'),size:12},namelength:-1},
      showlegend:false,hovermode:'x',margin:{l:8,b:24,t:12,r:14},...config,
      xaxis:{...axis,showgrid:false,...config.xaxis},
      yaxis:{...axis,gridcolor:css('line'),nticks:6,rangemode:'tozero',...config.yaxis}
    };
    Plotly.react(node,traces,layout,{responsive:true,displayModeBar:false,scrollZoom:false,displaylogo:false});
    if(!watchers.has(node)&&window.ResizeObserver){
      let w=node.clientWidth,h=node.clientHeight;
      const watch=new ResizeObserver(()=>{if((w!==node.clientWidth||h!==node.clientHeight)&&node.clientWidth&&node.clientHeight){w=node.clientWidth;h=node.clientHeight;Plotly.Plots.resize(node)}});
      watch.observe(node);watchers.set(node,watch);
    }
  }
  function scale(values){
    const max=Math.max(0,...values);
    const [k,name]=max>=1e9?[1e9,'milliards de F CFA']:max>=1e6?[1e6,'millions de F CFA']:max>=1e4?[1e3,'milliers de F CFA']:[1,'F CFA'];
    return {k,name,axis:{tickformat:k===1?',.0f':'.3~f'}};
  }
  function positions(values,n){
    if(values.length<=n)return values.map((_,i)=>i);
    return Array.from({length:n},(_,i)=>Math.round(i*(values.length-1)/(n-1)));
  }
  function revenue(rows,type='auto',id='revenueChart'){
    const node=el(id);if(!node||!rows.length)return;
    const [jade,blue,orchid,amber]=tones();
    const main=id==='revenueChart',color=main?jade:blue,other=main?orchid:amber;
    const ticks=positions(rows,node.clientWidth<400?4:node.clientWidth<590?5:7);
    const x=rows.map((_,i)=>i),u=scale(rows.flatMap(r=>[r.prior,r.revenue]));
    const hasPrev=rows.some(r=>r.prior_count>0||r.prior>0);
    if(type==='auto')type=rows.length<=10||rows.filter(r=>r.orders).length<rows.length*.6?'barres':'aires';
    const previous=rows.reduce((s,r)=>s+r.prior,0),current=rows.reduce((s,r)=>s+r.revenue,0);
    const duration=key=>rows[0][key].slice(0,5)+' au '+rows.at(-1)[key].slice(-10);
    legend(id+'Legend',[['Du '+duration('month'),color],...(hasPrev?[['Du '+duration('prior_label'),other,'dash']]:[])]);
    note(id+'Scale','Montants en '+u.name);
    note(id+'Insight',previous?((current<previous?'Baisse de ':current>previous?'Hausse de ':'CA stable · ')+amount(Math.abs(current-previous))+' par rapport aux '+rows.reduce((n,r)=>n+r.span,0)+' jours précédents.'):'Pas de CA antérieur exploitable pour cette comparaison.');
    const bars=type==='barres';
    const trace=(past)=>{
      const c=past?other:color;
      const y=rows.map(r=>(past?r.prior:r.revenue)/u.k);
      const h=rows.map(r=>{
        const n=past?r.prior_count:r.orders;
        return (past?r.prior_label:r.month)+'<br>'+amount(past?r.prior:r.revenue)+' · '+(n?n+' vente'+(n>1?'s':''):'aucune vente enregistrée');
      });
      const t={x,y,customdata:h,name:past?'Précédente':'Sélection',hovertemplate:'%{customdata}<extra>%{fullData.name}</extra>'};
      if(bars)return {...t,type:'bar',marker:{color:past?rgba(c,.58):c}};
      return {...t,type:'scatter',mode:past&&rows.length>12?'lines':'lines+markers',line:{width:past?2.2:3,color:c,dash:past?'dash':'solid'},
        marker:{color:c,size:rows.length<15?7:4.5},fill:!past&&type==='aires'?'tozeroy':'none',fillcolor:rgba(c,.095)};
    };
    const traces=hasPrev?[trace(false),trace(true)]:[trace(false)];
    const peak=rows.reduce((a,r,i)=>r.revenue>rows[a].revenue?i:a,0);
    if(!bars&&current>0)traces.push({type:'scatter',x:[peak],y:[rows[peak].revenue/u.k],mode:'markers',
      marker:{size:10,color,line:{width:2,color:css('card')}},hoverinfo:'skip'});
    if(bars&&hasPrev)el(id+'Legend')?.lastChild?.classList.remove('dash');
    draw(id,traces,{bargap:.22,bargroupgap:.06,barmode:'group',xaxis:{tickmode:'array',tickvals:ticks,ticktext:ticks.map(i=>rows[i].label),
      range:[-.55,rows.length-.45]},yaxis:u.axis});
  }
  function ranking(id,records,field,metric,colors){
    const box=el(id);if(!box)return;
    box.replaceChildren();
    let rows=records.map(r=>({label:r[field]||'Non renseigné',v:Number(r[metric])})).sort((a,b)=>b.v-a.v);
    const total=rows.reduce((n,r)=>n+r.v,0);
    if(!total){add(box,'p','Aucun montant positif à répartir.');return}
    if(rows.length>8)rows=[...rows.slice(0,7),{label:'Autres ('+(rows.length-7)+')',v:rows.slice(7).reduce((s,r)=>s+r.v,0)}];
    const top=rows[0];
    const captions={expenses:'des dépenses',channels:'du chiffre d’affaires'};
    note(id+'Insight',top.label+' représente '+percent(top.v/total*100)+' '+captions[id]+'.');
    if(id==='channels'){
      const host=el('canalPie');
      if(host){
        const labels=rows.map((v,i)=>String(i+1));
        draw('canalPie',[{type:'pie',values:rows.map(v=>v.v),labels,hole:.74,sort:false,direction:'clockwise',
          textinfo:'none',marker:{colors,line:{color:css('card'),width:3}},customdata:rows.map(r=>amount(r.v)),
          hovertemplate:'N° %{label} · %{customdata}<extra></extra>'}],
          {margin:{t:4,l:4,r:4,b:4},annotations:[{x:.5,y:.5,text:'<b>'+percent(top.v/total*100)+'</b><br>1er canal',showarrow:false,font:{size:13,color:css('ink')}}]});
      }
    }
    rows.forEach((r,i)=>{
      const row=add(box,'div','','viz-rank');row.style.setProperty('--swatch',colors[i%colors.length]);
      const label=add(row,'span','','viz-cat');add(label,'i',id==='channels'?String(i+1):'');label.append(document.createTextNode(r.label));
      add(row,'b',amount(r.v));add(row,'span',percent(100*r.v/total),'viz-share');
      const line=add(row,'div','','viz-track');add(line,'i','').style.width=(100*r.v/total)+'%';
    });
  }
  function forecasts(){
    if(!el('forecastChart'))return;
    const p=json('forecast-data'),past=p.history_values||[],est=p.future_values||[];
    if(!past.length||!est.length)return;
    const dates=p.history_dates.concat(p.future_dates),c=tones(),u=scale([...past,...est,...(p.daily_bands||[]).flat()]);
    const traces=[],legendItems=[['Ventes enregistrées',c[1]],['Prévision',c[2],'dash']];
    const band=p.daily_bands||[];
    if(band.length===est.length){
      for(const j of [0,1])traces.push({type:'scatter',x:p.future_dates,y:band.map(a=>a[j]/u.k),mode:'lines',
        hoverinfo:'skip',line:{width:0},fill:j?'tonexty':'none',fillcolor:rgba(c[2],.16)});
      legendItems.push(['Fourchette indicative',rgba(c[2],.42),'area']);
    }
    for(const future of [false,true]){
      const dates=future?p.future_dates:p.history_dates,vals=future?est:past;
      traces.push({type:'scatter',name:future?'Prévision':'Historique',x:dates,y:vals.map(v=>v/u.k),
        customdata:dates.map((d,i)=>day(d)+'<br>'+amount(vals[i])+(future&&band[i]?'<br>De '+amount(band[i][0])+' à '+amount(band[i][1]):'')),
        hovertemplate:'%{customdata}<extra>%{fullData.name}</extra>',mode:vals.length<=14?'lines+markers':'lines',
        line:{color:future?c[2]:c[1],width:2.7,dash:future?'dash':'solid'},marker:{symbol:future?'diamond':'circle'}});
    }
    legend('forecastLegend',legendItems);
    note('forecastScale','Montants en '+u.name+' · projection à partir du '+day(p.future_dates[0]));
    draw('forecastChart',traces,{xaxis:{type:'date',tickformat:'%d/%m',nticks:el('forecastChart').clientWidth<500?4:7},
      yaxis:u.axis,shapes:[{type:'line',x0:p.future_dates[0],x1:p.future_dates[0],yref:'paper',y0:0,y1:1,line:{width:1.5,dash:'dot',color:c[2]}}]});
  }
  function update(){
    const t=tones();
    if(el('sales90'))revenue(json('sales-series'),'barres','sales90');
    if(el('channels'))ranking('channels',json('channels-data'),'channel','revenue',[t[2],t[4],t[3],t[1],t[5],t[6],t[7],t[8]]);
    if(el('expenses'))ranking('expenses',json('expenses-data'),'category','total',[t[3],t[5],t[7],t[4],t[6],t[1],t[2],t[8]]);
    forecasts();
  }
  window.SenPerfCharts={revenue,render:draw,series:tones};
  document.addEventListener('DOMContentLoaded',update);
  window.addEventListener('senperf-palette-appliquee',update);
  let timer;
  window.addEventListener('resize',()=>{clearTimeout(timer);timer=setTimeout(()=>{
    update();
    if(el('revenueChart'))revenue(json('senperf-dashboard-data').monthly,document.querySelector('[data-chart="revenue"][aria-pressed="true"]')?.dataset.type||'auto');
  },220)});
})();
