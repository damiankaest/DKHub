// Test page, served by the dev server only (never part of the build): renders answer blocks the mapper produced.
import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import '../../src/styles.css';
import { Blocks } from '../../src/assistant/Blocks';
import blocks from './blocks.json';

function Page() {
  const [picked, setPicked] = useState('');
  const params = new URLSearchParams(location.search);
  return <main style={{ width: 360, padding: 12 }}>
    <Blocks blocks={blocks[params.get('case') || 'filled']} onChoose={params.has('nochoose') ? undefined : option => setPicked(option.id)}/>
    <output data-testid="picked">{picked}</output>
  </main>;
}
createRoot(document.getElementById('root')).render(<Page/>);
