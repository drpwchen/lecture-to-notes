// runs before the first paint: the choice made on any page of this site carries over
try{ var t=localStorage.getItem('l2n_theme'); if(t==='dark'||t==='light') document.documentElement.dataset.theme=t; }catch(e){}
