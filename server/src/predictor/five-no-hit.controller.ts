import { Body, Controller, Get, Post } from '@nestjs/common';
import { HistoryService } from '../history/history.service';
import {
  FiveNoHitLedgerDraw,
  FiveNoHitLedgerObservePayload,
  FiveNoHitLedgerService,
} from './five-no-hit-ledger.service';

@Controller('api/kill/five-no-hit')
export class FiveNoHitController {
  constructor(
    private readonly historyService: HistoryService,
    private readonly ledgerService: FiveNoHitLedgerService,
  ) {}

  private async loadDraws(): Promise<FiveNoHitLedgerDraw[]> {
    const raw = await this.historyService.findAll();
    return raw.map((r) => ({
      year: Number(r.year),
      No: Number(r.No),
      numbers: [r.n1, r.n2, r.n3, r.n4, r.n5, r.n6, r.n7].map(Number),
    }));
  }

  @Get('ledger')
  async getLedger() {
    return this.ledgerService.observe(await this.loadDraws());
  }

  @Post('ledger/observe')
  async observe(@Body() payload: FiveNoHitLedgerObservePayload) {
    return this.ledgerService.observe(await this.loadDraws(), payload);
  }
}
