import {useEffect, useState, type ComponentType} from 'react';

// apps/web/<feature>/route.tsx default-exports a Route. The folder owns its URL.
export interface Route {
  label: string;
  Page: ComponentType;
}

const modules = import.meta.glob<Route>('../*/route.tsx', {eager: true, import: 'default'});
const routes = Object.entries(modules).map(([file, route]) => ({
  ...route,
  path: file.split('/')[1] === 'shell' ? 'status' : file.split('/')[1],
}));

export function Router({home: Home}: {home: ComponentType}) {
  const [path, setPath] = useState(location.hash.slice(1));
  useEffect(() => {
    const navigate = () => setPath(location.hash.slice(1));
    window.addEventListener('hashchange', navigate);
    return () => window.removeEventListener('hashchange', navigate);
  }, []);
  const pages = [{path: '', label: '결정할 일', Page: Home}, ...routes];
  const current = pages.find(item => item.path === path);
  useEffect(() => {
    document.title = (current?.label ?? '찾을 수 없는 화면') + ' · Hearts';
  }, [current?.label]);
  return <>
    {import.meta.env.MODE === 'synthetic' && <aside className="simulation">합성 예제 · 실제 요청이나 변경이 아니에요.</aside>}
    <header><strong>Hearts</strong>
      <nav aria-label="주요 화면">{pages.map(item =>
        <a key={item.path} href={'#' + item.path} aria-current={path === item.path ? 'page' : undefined}>
          {item.label}
        </a>
      )}</nav>
    </header>
    <main>{current ? <current.Page /> : <h1>화면을 찾을 수 없어요.</h1>}</main>
  </>;
}
