import {createRoot} from 'react-dom/client';
import {Router} from '../router';
import {Decisions} from './decisions';
import './style.css';

createRoot(document.getElementById('root')!).render(<Router home={Decisions} />);
