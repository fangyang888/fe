import {buildFiveNoHit} from './fiveNoHit';

self.onmessage = (event: MessageEvent<{history: unknown}>) => {
  try {
    self.postMessage({result: buildFiveNoHit(event.data.history)});
  } catch (error) {
    self.postMessage({error: error instanceof Error ? error.message : '多维五不中计算失败'});
  }
};
