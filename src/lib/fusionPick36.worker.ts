import {buildFusionPick36} from './fusionPick36';

self.onmessage = (event: MessageEvent<{history: unknown}>) => {
  try {
    self.postMessage({result: buildFusionPick36(event.data.history)});
  } catch (error) {
    self.postMessage({error: error instanceof Error ? error.message : '多维融合 36 码计算失败'});
  }
};
